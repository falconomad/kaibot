import { useEffect, useState, type CSSProperties, type ReactNode, type SyntheticEvent } from "react";
import { PENDING, TILES, initials, logoSources, scaled, tintOf } from "../lib/tile";
export { LIGHT_TINTS, META, TILES, TILE_SCALE, TINTS, fmpLogo, logoSources } from "../lib/tile";
export type { TileColours } from "../data/logodata";
import {
  TICKERLOGOS, cachedTile, firstSample, hasImage, isBroken, keepImage, lookupDomain, markBroken, ownLogoUrl, peekDomain,
  sampleAndStore,
} from "../lib/logos";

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

/** Sample a loaded tickerlogos image off the render path (when the browser is idle), then redraw the tile. */
function scheduleSample(domain: string, img: HTMLImageElement, done: () => void) {
  const run = () => { if (sampleAndStore(domain, img)) done(); };
  const idle = (globalThis as { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
  if (idle) idle(run, { timeout: 1000 }); else setTimeout(run, 0);
}

/** The tile's two colours, as the CSS variables app.css's `.badge.ini` reads: dark, and light for the light theme. A row
 *  about the stock takes them too (colour v6): its tile's tint fades into the card (app.css .hold-row, .tinted .row). */
export function tint(s: string) {
  const [d, l] = tintOf(s);
  return { "--tint": d, "--tint-l": l } as CSSProperties;
}

/** A company tile: an iOS-style squircle (app.css .badge) with the company's logo on its own colour, or its initials.
 *  The tile is laid out at its size before the logo arrives, and the logo fades in when it has loaded, the first time
 *  only: an image already loaded on this page (lib/logos.ts keepImage) is drawn at once, eager, already faded in. */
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
  const cdn = !!src && !!domain && src.startsWith(TICKERLOGOS);
  const t = TILES[symbol];
  // A precomputed colour only for the image it was sampled from; the tickerlogos image otherwise takes the browser's
  // sample for its domain once there is one; anything else (FMP, not sampled yet) sits on the soft white tile.
  const own = src && t?.sampled && t.bg && t.from === src ? { bg: t.bg, pad: t.pad } : null;
  const tile = own ?? (cdn ? cachedTile(domain) : undefined) ?? PENDING;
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
            if (cdn && !own && !cachedTile(domain) && firstSample(domain!)) scheduleSample(domain!, img, () => resampled((n) => n + 1));
          }}
          onError={() => { markBroken(src); setLoaded(false); setFailed((f) => [...f, src]); }} />
      </span>
    );
  // The initials fit inside the tile's curve (Initials, below), when no logo loads
  return <Initials symbol={symbol} size={size} label={label} sr={sr} vt={vt} whole={whole} />;
}

/** The initials, when no logo loads (lib/tile.ts sizes them). */
function Initials({ symbol, size, label, sr, vt, whole }: { symbol: string; size: number; label: boolean; sr: Record<string, unknown>; vt?: CSSProperties; whole: boolean }) {
  const f = initials(symbol, size, whole);
  return (
    <span className="badge ini" style={{ width: f.width, height: size, flex: "none", ...tint(symbol), fontSize: f.font, ...vt }} {...sr}>{/* token-exempt: initials fitted to the tile, a glyph */}
      {label ? <span aria-hidden="true">{f.text}</span> : f.text}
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
