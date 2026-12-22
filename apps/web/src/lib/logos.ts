// Company logos from AllInvestView's free ticker-logo CDN (stakeholder, 18 Nov 2026): https://cdn.tickerlogos.com/{domain},
// a PNG with transparency, CORS open, 404 when there is none. The domain is the company's website: from symbols.json for
// our own list (the build's cut, data/logodata.ts), else from /api/logo-domain (api/logo-domain.ts), kept in memory and in localStorage.
// Attribution is required: a visible plain link to CREDIT_URL in the app shell (components/Shell.tsx, LogoCredit).
//
// Tile colour for any ticker: the logo is drawn on a small canvas after it has loaded and read back with
// the rule of lib/logotile.ts, kept per domain (or address) in localStorage. Until then, or when it cannot be read, the soft
// white tile. Every storage call is wrapped: private mode, a full quota or storage turned off only cost the cache.
//
// The images themselves (owner, 14 Dec 2026: "logos are re-fetched and re-drawn on every tab switch"): an image that
// has loaded is kept decoded in memory for the page's life (keepImage), so a tile that mounts again draws it at once,
// on its stored colour, with no placeholder and no fade. Across restarts the service worker keeps the tickerlogos files
// in its own Cache Storage bucket (pwa/sw.ts). Images never go to localStorage.
// P7-9 (#1640), X7-6 (#1681): the browser loads every one of these images from kaibo's own /api/logo (ownLogoUrl,
// api/logo.ts), never from the outside hosts named here; their URLs stay the logos' names (fallback order, colours).
import KNOWN from "virtual:kb-logo-meta";
import { SIDE, type Tile, tileFromPixels } from "./logotile";

export const TICKERLOGOS = "https://cdn.tickerlogos.com/";
export const CREDIT_URL = "https://www.allinvestview.com/tools/ticker-logos/";
export const TICKER = /^[A-Z]{1,5}([.][A-Z])?$/;
/** At most this many /api/logo-domain calls in flight from one page; the rest wait their turn. */
export const MAX_LOOKUPS = 6;
const DOMAINS_KEY = "kb.logo-domains.v1", TILES_KEY = "kb.logo-tiles.v2" /* v2: the logo's own background, 22 Dec 2026 */;
const DAY = 864e5, FOUND_TTL = 30 * DAY, MISS_TTL = DAY;
const HOST = /^(?=.{4,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*\.[a-z]{2,63}$/;

export const isDomain = (d: unknown): d is string => typeof d === "string" && HOST.test(d);
export const tickerLogo = (domain: string) => TICKERLOGOS + domain;

/** P7-9 (#1640), X7-6 (#1681): the address the browser really loads a logo from: kaibo's own /api/logo (api/logo.ts),
 *  which fetches the same upstream image server-side and lets the CDN keep it, so no tile tells an outside host which
 *  stocks are on screen. The upstream URL stays the logo's name everywhere else (fallback order, tile colours, the
 *  in-memory image cache). An address of no known source is returned as it is. */
export function ownLogoUrl(upstream: string): string {
  if (upstream.startsWith(TICKERLOGOS)) {
    const d = upstream.slice(TICKERLOGOS.length);
    return isDomain(d) ? `/api/logo?t=${d}` : upstream;
  }
  const fh = /^https:\/\/static(2|9)\.finnhub\.io\/file\/publicdatany\/finnhubimage\/stock_logo\/([A-Z0-9.]{1,16})\.png$/.exec(upstream);
  if (fh) return `/api/logo?f=${fh[2]}${fh[1] === "9" ? "&h=9" : ""}`;
  const fmp = /^https:\/\/financialmodelingprep\.com\/image-stock\/([A-Z]{1,5}(?:\.[A-Z])?)\.png$/.exec(upstream);
  if (fmp) return `/api/logo?m=${fmp[1]}`;
  return upstream;
}

// ------------------------------------------------------------------ storage (never throws)
function readStore<T>(key: string): Record<string, T> {
  try {
    const v = JSON.parse(globalThis.localStorage?.getItem(key) ?? "null");
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch { return {}; }
}
function writeStore(key: string, map: Record<string, unknown>) {
  try { globalThis.localStorage?.setItem(key, JSON.stringify(map)); } catch { /* the memory copy still works */ }
}

// ------------------------------------------------------------------ domains
type Saved = [string | null, number];
let saved: Record<string, Saved> | null = null;         // localStorage's copy, read once per page
const session = new Map<string, string | null>();         // answers of this page (errors included, not saved)
const inflight = new Map<string, Promise<string | null>>();
const queue: (() => void)[] = [];
let active = 0;

const savedMap = () => (saved ??= readStore<Saved>(DOMAINS_KEY));

/** What we already know about a symbol's domain, without asking: `undefined` means it must be looked up. */
export function peekDomain(symbol: string, now = Date.now()): { domain: string | null } | undefined {
  if (!TICKER.test(symbol)) return { domain: null };
  const own = KNOWN[symbol]?.domain;
  if (isDomain(own)) return { domain: own };
  if (session.has(symbol)) return { domain: session.get(symbol)! };
  const s = savedMap()[symbol];
  if (Array.isArray(s) && typeof s[1] === "number") {
    const [d, at] = s;
    if (d === null && now - at < MISS_TTL) return { domain: null };
    if (isDomain(d) && now - at < FOUND_TTL) return { domain: d };
  }
  return undefined;
}

function remember(symbol: string, domain: string | null, persist: boolean) {
  session.set(symbol, domain);
  if (!persist) return;
  const map = savedMap();
  map[symbol] = [domain, Date.now()];
  writeStore(DOMAINS_KEY, map);
}

function slot<T>(job: () => Promise<T>): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const run = () => {
      active++;
      job().then(resolve, reject).finally(() => { active--; queue.shift()?.(); });
    };
    if (active < MAX_LOOKUPS) run(); else queue.push(run);
  });
}

type Fetch = (url: string, init?: RequestInit) => Promise<Response>;

/** The symbol's company domain, asking /api/logo-domain when it is not known yet (one request per symbol per page). */
export function lookupDomain(symbol: string, fetchFn: Fetch = (u, i) => fetch(u, i)): Promise<string | null> {
  const hit = peekDomain(symbol);
  if (hit) return Promise.resolve(hit.domain);
  const running = inflight.get(symbol);
  if (running) return running;
  const p = slot(async () => {
    try {
      const timeout = typeof AbortSignal !== "undefined" && "timeout" in AbortSignal ? AbortSignal.timeout(8000) : undefined;
      const r = await fetchFn(`/api/logo-domain?symbol=${encodeURIComponent(symbol)}`, { signal: timeout });
      if (r.status === 404) { remember(symbol, null, true); return null; }
      const body = r.ok ? ((await r.json()) as { domain?: unknown }) : null;
      if (body && isDomain(body.domain)) { remember(symbol, body.domain, true); return body.domain; }
    } catch { /* offline, dev server, a bad answer: none for this page */ }
    remember(symbol, null, false);
    return null;
  }).finally(() => inflight.delete(symbol));
  inflight.set(symbol, p);
  return p;
}

// ------------------------------------------------------------------ tile colours (the rule: lib/logotile.ts)
export interface CanvasLike {
  width: number; height: number;
  getContext(kind: "2d", opts?: { willReadFrequently?: boolean }): {
    drawImage(img: CanvasImageSource, x: number, y: number, w: number, h: number): void;
    getImageData(x: number, y: number, w: number, h: number): { data: ArrayLike<number> };
  } | null;
}
const newCanvas = (): CanvasLike => document.createElement("canvas") as unknown as CanvasLike;

/** Read a loaded image's tile on a small canvas. null when it cannot be read: a tainted canvas (no CORS), no canvas,
 *  an empty or broken image. Never throws. */
export function sampleImage(img: HTMLImageElement, makeCanvas: () => CanvasLike = newCanvas): Tile | null {
  try {
    const nw = img.naturalWidth, nh = img.naturalHeight;
    if (!nw || !nh) return null;
    const k = Math.min(1, SIDE / nw, SIDE / nh);
    const w = Math.max(1, Math.round(nw * k)), h = Math.max(1, Math.round(nh * k));
    const c = makeCanvas();
    c.width = w; c.height = h;
    const ctx = c.getContext("2d", { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(img, 0, 0, w, h);
    return tileFromPixels(ctx.getImageData(0, 0, w, h).data, w, h);
  } catch { return null; }
}

let tiles: Record<string, Tile> | null = null;
const tileMap = () => {
  if (!tiles) try { globalThis.localStorage?.removeItem("kb.logo-tiles.v1"); } catch { /* the old rule's colours: only space */ }
  return (tiles ??= readStore<Tile>(TILES_KEY));
};
const isTile = (t: unknown): t is Tile => !!t && typeof t === "object" && /^#[0-9A-F]{6}$/.test((t as Tile).bg) && typeof (t as Tile).pad === "number";

/** The browser's sample of this logo, if one was taken (on this or an earlier visit). `key`: its tickerlogos domain, or
 *  the whole address of a logo from another source. */
export function cachedTile(key: string | null | undefined): Tile | undefined {
  if (!key) return undefined;
  const t = tileMap()[key];
  return isTile(t) ? t : undefined;
}

/** Sample a loaded logo and keep the answer under its key. null (and nothing kept) when it cannot be read. */
export function sampleAndStore(key: string, img: HTMLImageElement, makeCanvas?: () => CanvasLike): Tile | null {
  const t = sampleImage(img, makeCanvas);
  if (!t) return null;
  const map = tileMap();
  map[key] = t;
  writeStore(TILES_KEY, map);
  return t;
}

// ------------------------------------------------------------------ images kept for the page's life (memory only)
/** At most this many decoded images are held; past it the one used longest ago is let go. */
export const MAX_IMAGES = 400;
const images = new Map<string, HTMLImageElement>();   // URL -> the loaded image, most recently used last
const broken = new Set<string>();                     // URLs that failed on this page (404, not an image)
const tried = new Set<string>();                      // logos (by key) whose colour step already ran on this page

/** Whether this URL's image has loaded on this page and is still held: the tile can draw it at once. */
export function hasImage(src: string): boolean {
  const img = images.get(src);
  if (!img) return false;
  images.delete(src); images.set(src, img);
  return true;
}

/** Keep a loaded image (decoded) for the rest of the page's life. */
export function keepImage(src: string, img: HTMLImageElement) {
  images.delete(src); broken.delete(src); images.set(src, img);
  while (images.size > MAX_IMAGES) images.delete(images.keys().next().value as string);
  try { img.decode?.().catch(() => { /* still drawable once loaded */ }); } catch { /* no decode() */ }
}

/** A source that failed to load is skipped by tiles mounted later on this page (only while online: offline it is
 *  tried again on the next mount). */
export function markBroken(src: string) {
  images.delete(src);
  if (globalThis.navigator?.onLine !== false) broken.add(src);
}
export const isBroken = (src: string) => broken.has(src);

/** True once per logo per page: the colour step runs at most once, even when its sample cannot be read. */
export function firstSample(key: string): boolean {
  if (tried.has(key)) return false;
  tried.add(key);
  return true;
}

/** Tests only: forget this page's caches (and, unless asked to keep it, what localStorage holds). */
export function _resetLogoCaches({ keepStorage = false } = {}) {
  saved = null; tiles = null; session.clear(); inflight.clear(); queue.length = 0; active = 0;
  images.clear(); broken.clear(); tried.clear();
  if (!keepStorage) try { globalThis.localStorage?.removeItem(DOMAINS_KEY); globalThis.localStorage?.removeItem(TILES_KEY); } catch { /* none */ }
}
