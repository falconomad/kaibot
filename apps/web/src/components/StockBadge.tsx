import { useEffect, useState, type CSSProperties, type SyntheticEvent } from "react";
import { PENDING, TILES, initials, logoSources, scaled, tintOf } from "../lib/tile";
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

/** Sample a loaded logo off the render path (when the browser is idle), then draw the tile, with or without a sample. */
function scheduleSample(key: string, img: HTMLImageElement, done: () => void) {
  const run = () => { sampleAndStore(key, img); done(); };
  const idle = (globalThis as { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
  if (idle) idle(run, { timeout: 300 }); else setTimeout(run, 0);
}

/** The tile's two colours, as the CSS variables app.css's `.badge.ini` reads: dark, and light for the light theme. The
 *  row itself stays plain (owner, 22 Dec 2026). */
function tint(s: string) {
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
  const box = { width: size, height: size, flex: "none" as const };
  // Still looking the domain up: a grey placeholder at the tile's size, and no image yet (no flash of another logo). The
  // initials are only for a stock with no logo: letters that a logo then replaced read as a page still jumping (owner,
  // 24 Dec 2026; it replaces S7-14's initials here).
  if (!found) return <span className="badge wait" style={{ ...box, ...vt }} {...sr} />;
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
      <span className={loaded || kept ? "badge logo" : "badge logo wait"} style={{ ...box, "--tile-bg": tile.bg, "--tile-pad": `${tile.pad}%`, ...vt } as CSSProperties} {...sr}>
        {/* P7-9 / X7-6: loaded from kaibo's own address (lib/logos.ts ownLogoUrl), so no CORS is needed for the colour */}
        <img key={src} src={ownLogoUrl(src)} alt="" width={size} height={size} loading={kept ? "eager" : "lazy"} decoding={kept ? "sync" : "async"}
          referrerPolicy="no-referrer" className={loaded || kept ? "loaded" : undefined}
          onLoad={(e: SyntheticEvent<HTMLImageElement>) => {
            const img = e.currentTarget, show = () => setLoaded(true);
            keepImage(src, img);
            // its colour first, then the picture: a logo that came in small on white and then grew was one more jump
            if (key && !own && !cachedTile(key) && firstSample(key)) scheduleSample(key, img, show); else show();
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
