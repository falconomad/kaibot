// GET /api/logo?t=<company domain> | ?f=<Finnhub file>[&h=9] | ?m=<ticker>  ->  the logo image, from kaibo's own address
// (P7-9 #1640, X7-6 #1681).
//
// Before, every stock tile was a request from the owner's browser to one to three outside hosts (AllInvestView's
// tickerlogos CDN, Finnhub, Financial Modeling Prep) naming the company: together, the list of what the run holds. Now the
// browser asks only this site; this function fetches the same image server-side and Vercel's CDN keeps it, so each logo
// leaves our servers once a month at most, never with the owner's address.
//
// - Exactly one source per request, each a fixed upstream URL built here from a validated value (never a URL passed in):
//     t: a plain hostname        -> https://cdn.tickerlogos.com/<domain>
//     f: a Finnhub file name     -> https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/<f>.png (h=9: static9)
//     m: a ticker                -> https://financialmodelingprep.com/image-stock/<ticker>.png
//   Anything else is a 400 and nothing is fetched.
// - Only a raster image is passed on (png, jpeg, webp, gif), at most 256 kB; never SVG or HTML, which could run as a page
//   of this site. The answer carries its own `sandbox` CSP and nosniff besides the site's headers.
// - Found: kept by the browser and the CDN for 30 days (immutable: one address, one image). Not found: one day. Upstream
//   errors, timeouts and refusals are never cached.
// - Public data, so no auth; each instance limits each caller and its own upstream calls, as api/logo-domain.ts does.
// - `&tile=1` beside any of the three: instead of the image, the colour the tile under it takes, {"bg":"#0052CC","pad":0},
//   by the rule the browser uses (src/lib/logotile.ts); {} when the image is no PNG or cannot be read. The phones ask it for
//   a stock that data/logo_colors.json does not have, because they cannot read an image's pixels. The same checks, limits
//   and caching as the image: nothing about the image or the caller goes anywhere else.
import { pngPixels } from "./_png.js";
import { SIDE, tileFromPixels } from "../src/lib/logotile.js";

type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

export const CACHE_FOUND = "public, max-age=2592000, s-maxage=2592000, immutable";
export const CACHE_MISS = "public, max-age=86400, s-maxage=86400";
export const MAX_BYTES = 256 * 1024;
const TICKER = /^[A-Z]{1,5}([.][A-Z])?$/;
const FINNHUB_FILE = /^[A-Z0-9.]{1,16}$/;
const LABEL = /^(?!-)[a-z0-9-]{1,63}(?<!-)$/;
const RASTER = /^image\/(png|jpeg|webp|gif)\b/i;

export function isHost(d: string): boolean {
  if (d.length < 4 || d.length > 253) return false;
  const labels = d.split(".");
  return labels.length >= 2 && labels.every((l) => LABEL.test(l)) && /^[a-z]{2,63}$/.test(labels[labels.length - 1]);
}

/** The one upstream URL a request names, or null when it names none or anything else. */
export function upstreamFor(search: URLSearchParams): string | null {
  const keys = [...search.keys()].sort();
  const one = (k: string) => search.getAll(k).length === 1 ? search.get(k)! : null;
  if (keys.length === 1 && keys[0] === "t") { const d = one("t"); return d && isHost(d) ? `https://cdn.tickerlogos.com/${d}` : null; }
  if (keys.length === 1 && keys[0] === "m") { const s = one("m"); return s && TICKER.test(s) ? `https://financialmodelingprep.com/image-stock/${s}.png` : null; }
  if ((keys.length === 1 && keys[0] === "f") || (keys.length === 2 && keys[0] === "f" && keys[1] === "h")) {
    const f = one("f"), h = keys.length === 2 ? one("h") : "2";
    if (!f || !FINNHUB_FILE.test(f) || (h !== "2" && h !== "9")) return null;
    return `https://static${h}.finnhub.io/file/publicdatany/finnhubimage/stock_logo/${f}.png`;
  }
  return null;
}

/** Sliding-window counters, per instance (as api/logo-domain.ts). */
export function newLimits({ perIp = 240, upstream = 300, windowMs = 60_000 } = {}) {
  const hits = new Map<string, number[]>();
  const take = (key: string, max: number, now: number): number => {
    const ts = (hits.get(key) ?? []).filter((t) => now - t < windowMs);
    if (ts.length >= max) { hits.set(key, ts); return Math.max(1, Math.ceil((ts[0] + windowMs - now) / 1000)); }
    ts.push(now);
    hits.set(key, ts);
    if (hits.size > 5000) for (const [k, v] of hits) if (!v.some((t) => now - t < windowMs)) hits.delete(k);
    return 0;
  };
  return { caller: (ip: string, now: number) => take(`ip:${ip}`, perIp, now), upstream: (now: number) => take("upstream", upstream, now) };
}
type Limits = ReturnType<typeof newLimits>;
const LIMITS = newLimits();

const SAFE = { "x-content-type-options": "nosniff", "content-security-policy": "default-src 'none'; sandbox" };
const fail = (status: number, cache: string, extra: Record<string, string> = {}) =>
  new Response(null, { status, headers: { "cache-control": cache, ...SAFE, ...extra } });

export async function handle(req: Request, fetchFn: Fetch = fetch, limits: Limits = LIMITS, now = Date.now()): Promise<Response> {
  if (req.method !== "GET" && req.method !== "HEAD") return fail(405, "no-store", { allow: "GET, HEAD" });
  const search = new URL(req.url).searchParams, asked = search.getAll("tile");
  search.delete("tile");
  const upstream = upstreamFor(search);
  if (!upstream || asked.length > 1 || (asked.length && asked[0] !== "1")) return fail(400, "no-store");
  const ip = (req.headers.get("x-real-ip") || req.headers.get("x-forwarded-for")?.split(",")[0] || "unknown").trim();
  const wait = limits.caller(ip, now) || limits.upstream(now);
  if (wait) return fail(429, "no-store", { "retry-after": String(wait) });
  let r: Response;
  try {
    r = await fetchFn(upstream, { headers: { accept: "image/png,image/webp,image/jpeg,image/gif;q=0.9" }, redirect: "follow", signal: AbortSignal.timeout(5000) });
  } catch (e) {
    console.warn("logo: upstream failed", (e as Error).name);
    return fail(502, "no-store");
  }
  if (r.status === 404 || r.status === 403 || r.status === 410) return fail(404, CACHE_MISS);
  if (!r.ok) return fail(502, "no-store");
  const type = r.headers.get("content-type") ?? "";
  if (!RASTER.test(type)) return fail(404, CACHE_MISS);
  const len = Number(r.headers.get("content-length") ?? "0");
  if (len > MAX_BYTES) return fail(404, CACHE_MISS);
  const body = new Uint8Array(await r.arrayBuffer());
  if (body.byteLength === 0 || body.byteLength > MAX_BYTES) return fail(404, CACHE_MISS);
  if (asked.length) {
    const px = await pngPixels(body, SIDE), t = px && tileFromPixels(px.data, px.w, px.h);
    return new Response(req.method === "HEAD" ? null : JSON.stringify(t ? { bg: t.bg, pad: t.pad } : {}), { status: 200,
      headers: { "content-type": "application/json", "cache-control": CACHE_FOUND, ...SAFE } });
  }
  return new Response(req.method === "HEAD" ? null : body, { status: 200,
    headers: { "content-type": type.split(";")[0].trim().toLowerCase(), "content-length": String(body.byteLength), "cache-control": CACHE_FOUND, ...SAFE } });
}

export async function GET(request: Request): Promise<Response> {
  return handle(request);
}
export const HEAD = GET;
