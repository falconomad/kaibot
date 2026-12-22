import { useEffect, useState, type CSSProperties, type ReactNode, type SyntheticEvent } from "react";
import meta from "virtual:kb-logo-meta";
import tiles from "virtual:kb-logo-tiles";
import type { TileColours } from "../data/logodata";
import {
  TICKER, TICKERLOGOS, cachedTile, firstSample, hasImage, isBroken, keepImage, lookupDomain, markBroken, ownLogoUrl, peekDomain,
  sampleAndStore, tickerLogo,
} from "../lib/logos";

/** Logo and domain per stock (the build's cut of symbols.json, data/logodata.ts): the names are not in the first load,
 *  they are in lib/companies.ts. */
export const META = meta;
export type { TileColours };
/** Not sampled yet: a soft white tile, as most logos are drawn on. */
const PENDING = { bg: "var(--grey-50)", pad: 12 };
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

/** The symbol's domain: known at once for our list and for anything looked up before; otherwise `undefined` while
 *  /api/logo-domain is asked (at most 6 at once per page, lib/logos.ts), then the answer. */
function useLogoDomain(symbol: string) {
  const [, rerender] = useState(0);
  const hit = peekDomain(symbol);
  useEffect(() => {
    if (hit) return;
    let live = true;
    void lookupDomain(symbol).then(() => { if (live) rerender((n) => n + 1); });
    return () => { live = false; };
  }, [symbol, !!hit]);
  return hit;
}

/** Sample a loaded logo off the render path (when the browser is idle), then redraw the tile. */
function scheduleSample(key: string, img: HTMLImageElement, done: () => void) {
  const run = () => { if (sampleAndStore(key, img)) done(); };
  const idle = (globalThis as { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
  if (idle) idle(run, { timeout: 1000 }); else setTimeout(run, 0);
}

/** The tile's two colours, as the CSS variables app.css's `.badge.ini` reads: dark, and light for the light theme. A row
 *  about the stock takes them too (colour v6): its tile's tint fades into the card (app.css .hold-row, .tinted .row). */
export function tint(s: string) {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return { "--tint": TINTS[h % TINTS.length], "--tint-l": LIGHT_TINTS[h % TINTS.length] } as CSSProperties;
}

/** A company tile: an iOS-style squircle (app.css .badge) with the company's logo on its own colour, or its initials.
 *  The tile is laid out at its size before the logo arrives, and the logo fades in when it has loaded, the first time
 *  only: an image already loaded on this page (lib/logos.ts keepImage) is drawn at once, eager, already faded in. */
/** Every tile is drawn 8% larger than the size it is given (stakeholder, 17 Nov 2026: "increase logo sizes in all
 *  screens up by 5-10%"), so call sites keep their sizes and the scale lives here. */
export const TILE_SCALE = 1.08;
const scaled = (n: number) => Math.round(n * TILE_SCALE);

/** For screen readers (#327) a tile is decoration: it sits beside its ticker, so it is hidden and the ticker is read once,
 *  from the text. `label`: the tile stands alone as the only label (no ticker in text beside it), so it is an image
 *  named by its ticker. */
/** `vt`: the shared-move name while a navigation runs (lib/sharedTile.ts), on the tile's own box. */
/** `whole`: the initials show the whole ticker, never cut (stacked tiles, #1943); a five-letter one makes its tile wider. */
export function StockBadge({ symbol, size: base = 40, label = false, vt, whole = false }: { symbol: string; size?: number; label?: boolean; vt?: CSSProperties; whole?: boolean }) {
  const size = scaled(base);
  const sr = label ? { role: "img" as const, "aria-label": symbol } : { "aria-hidden": true as const };
  const found = useLogoDomain(symbol);
  const [failed, setFailed] = useState<string[]>([]);  // sources that did not load, so the next one is tried
  const [loaded, setLoaded] = useState(false);
  const [, resampled] = useState(0);
  const box = { width: size, height: size, flex: "none" as const };
  // Still looking the domain up: S7-14 (#1679) the stock's tinted initials, laid out at its size, never a blank white tile,
  // and no image yet (no flash of another logo).
  if (!found) return <Initials symbol={symbol} size={size} label={label} sr={sr} vt={vt} whole={whole} />;
  const domain = found.domain;
  const src = logoSources(symbol, domain).find((s) => !failed.includes(s) && !isBroken(s));
  // the browser's samples are kept per tickerlogos domain, or per address for the other two sources
  const key = src && domain && src.startsWith(TICKERLOGOS) ? domain : src;
  const t = TILES[symbol];
  // A precomputed colour only for the image it was sampled from; otherwise the browser's own sample of the image once
  // there is one (owner, 22 Dec 2026: from any source, all come from this site); until then the soft white tile.
  const own = src && t?.sampled && t.bg && t.from === src ? { bg: t.bg, pad: t.pad } : null;
  const tile = own ?? cachedTile(key) ?? PENDING;
  const kept = !!src && hasImage(src);   // loaded before on this page: drawn at once, no fade, no colour step
  if (src)
    return (
      <span className="badge logo" style={{ ...box, "--tile-bg": tile.bg, "--tile-pad": `${tile.pad}%`, ...vt } as CSSProperties} {...sr}>
        {/* P7-9 / X7-6: loaded from kaibo's own address (lib/logos.ts ownLogoUrl), so no CORS is needed for the colour */}
        <img key={src} src={ownLogoUrl(src)} alt="" width={size} height={size} loading={kept ? "eager" : "lazy"} decoding={kept ? "sync" : "async"}
          referrerPolicy="no-referrer" className={loaded || kept ? "loaded" : undefined}
          onLoad={(e: SyntheticEvent<HTMLImageElement>) => {
            const img = e.currentTarget;
            keepImage(src, img);
            if (!kept) setLoaded(true);
            if (key && !own && !cachedTile(key) && firstSample(key)) scheduleSample(key, img, () => resampled((n) => n + 1));
          }}
          onError={() => { markBroken(src); setLoaded(false); setFailed((f) => [...f, src]); }} />
      </span>
    );
  // The initials fit inside the tile's curve (Initials, below), when no logo loads
  return <Initials symbol={symbol} size={size} label={label} sr={sr} vt={vt} whole={whole} />;
}

/** The initials fit inside the tile's curve (about 84% of its width, a bold capital about 0.72 of the size wide), at the
 *  12 px minimum: four letters where they fit, else three. */
function Initials({ symbol, size, label, sr, vt, whole }: { symbol: string; size: number; label: boolean; sr: Record<string, unknown>; vt?: CSSProperties; whole: boolean }) {
  const letters = symbol.replace(/\W/g, "");
  const box = { width: whole ? (letters.length > 4 ? Math.max(size, Math.ceil(letters.length * 9.2) + 6) : size) : size, height: size, flex: "none" as const };
  const fit = (n: number) => Math.min(Math.round(size * 0.3), Math.floor((size * 0.84) / (n * 0.72)));
  const n = whole ? letters.length : Math.min(letters.length, fit(4) >= 12 ? 4 : 3);
  return (
    <span className="badge ini" style={{ ...box, ...tint(symbol), fontSize: Math.max(12, fit(n)), ...vt }} {...sr}>{/* token-exempt: initials fitted to the tile, a glyph */}
      {label ? <span aria-hidden="true">{letters.slice(0, n)}</span> : letters.slice(0, n)}
    </span>
  );
}

/** The same tile for a row with no company (a halt, a note): a neutral squircle with a small icon, so rows line up. */
export function SystemTile({ size: base = 36, tone, children }: { size?: number; tone?: string; children: ReactNode }) {
  const size = scaled(base);
  return <span className={`badge sys${tone ? ` ${tone}` : ""}`} style={{ width: size, height: size, flex: "none" }} aria-hidden="true">{children}</span>;
}

/** Logo + ticker + a line under it, for tables and lists. The company name is `sub={companyName(symbol)}`
 *  (lib/companies.ts), so the names stay out of the first load. */
export function StockCell({ symbol, sub }: { symbol: string; sub: React.ReactNode }) {
  return (
    <span className="stockcell">
      <StockBadge symbol={symbol} size={36} />
      <span className="stockcell-text">
        <b>{symbol}</b>
        <span className="muted">{sub}</span>
      </span>
    </span>
  );
}
