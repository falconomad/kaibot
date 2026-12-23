// GET /api/news: the main stock news for the news card on Home (owner, 23 Dec 2026: "ticker shouldn't focus on the news
// related to holding stocks, it should take the main stock news and cycle through them"). Display only.
//
// 1. Owner only, asked first on every request, as api/marks.ts: the caller's own session asks kb_me; anyone whose answer
//    is not owner true gets 403. The news licence is the owner's own use (config/sources.yaml, alpaca_news_rest).
// 2. The data pair of the second, empty paper account only (#835, docs/ops/secrets.md). Without it: {available: false},
//    and the page shows the engine's own headlines (kb_headlines) as before.
// 3. One GET of the data host's news address for MAIN, the largest US companies. The feed without symbols is mostly small
//    companies outside the US, and it has no stories filed under the index funds (both looked at on 23 Dec 2026), so "main" is the
//    biggest names. Routine lines (price targets, ratings, holdings notices) are left out, and no company has more than
//    PER_COMPANY stories, so one name cannot fill the card.
// 4. At most one upstream read in MIN_GAP_MS per instance, whatever happens; requests together share it. That is at most
//    12 an hour of the `alpaca` budget. After a failure the last good answer is served for KEEP_MS. One memory for
//    everyone: the answer is the same for every caller, and only the owner gets it.
// This file sends Alpaca a GET to one fixed address and holds no other. Keys are never logged or returned.

declare const process: { env: Record<string, string | undefined> };

type Env = Record<string, string | undefined>;
type Fetch = typeof fetch;
type Obj = Record<string, unknown>;

export const NEWS_URL = "https://data.alpaca.markets/v1beta1/news";
export const MIN_GAP_MS = 5 * 60_000;
export const KEEP_MS = 60 * 60_000;
/** The owner check is given up after this long, and so is the news read. */
export const TIMEOUT_MS = 4_000;
/** Stories older than this are not news: long enough to have some after a weekend. */
export const MAX_AGE_MS = 3 * 24 * 3_600_000;
export const MAX_ITEMS = 20;
export const PER_COMPANY = 2;
/** The largest US companies across the sectors, as of December 2026. A list for display: nothing trades on it. */
export const MAIN = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "BRK.B", "JPM", "LLY", "V", "MA", "WMT", "COST", "XOM", "CVX", "UNH", "JNJ",
  "ORCL", "NFLX", "HD", "PG", "BAC", "GS", "KO", "MCD", "DIS", "AMD", "INTC", "MU", "CRM", "PLTR", "CAT", "BA", "GE"] as const;
/** Routine lines that say nothing about the company. */
export const ROUTINE = /price target|target price|\bPT\b|\bratings?\b(?! agency)|voting rights|major holding|cash distributions?|\b(?:maintains|reiterates|reaffirms)\b/i;

export interface Story { id: number; symbols: string[]; headline: string; from: string; url: string | null; created_at: string }
export interface Answer { available: boolean; as_of: string | null; items: Story[] }
export interface Cache { called: number; good: { at: number; items: Story[] } | null; flight: Promise<Answer> | null }
export const newCache = (): Cache => ({ called: -Infinity, good: null, flight: null });
const CACHE = newCache();
const NONE: Answer = { available: false, as_of: null, items: [] };

class HttpError extends Error { constructor(public status: number) { super(`HTTP ${status}`); this.name = "HttpError"; } }
class RpcError extends Error { constructor(public status: number, public code: string) { super(`rpc ${status} ${code}`); this.name = "RpcError"; } }

const obj = (v: unknown): Obj | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : null);
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });
const why = (e: unknown) => (e instanceof HttpError || e instanceof RpcError ? e.message : e instanceof Error ? e.name : "error");

/** The one address this file asks. */
export const newsUrl = (now: number) =>
  `${NEWS_URL}?symbols=${MAIN.join(",")}&limit=50&sort=desc&start=${encodeURIComponent(new Date(now - MAX_AGE_MS).toISOString())}`;

/** The feed's answer -> the stories to show, newest first: a main company's, not routine, each headline once. The page
 *  cleans the text and checks the link again (lib/headlines.ts parseHeadline). */
export function storiesOf(body: unknown, now: number): Story[] {
  const rows = obj(body)?.news;
  if (!Array.isArray(rows)) throw new Error("unexpected answer");
  const main = new Set<string>(MAIN), seen = new Set<string>(), count = new Map<string, number>(), out: Story[] = [];
  const read = rows.map(obj).flatMap((r) => {
    const at = typeof r?.created_at === "string" ? Date.parse(r.created_at) : NaN, headline = typeof r?.headline === "string" ? r.headline.trim() : "";
    const symbol = Array.isArray(r?.symbols) ? r.symbols.find((s): s is string => typeof s === "string" && main.has(s)) : undefined;
    return r && headline && symbol && Number.isFinite(at) && now - at <= MAX_AGE_MS ? [{ r, at, headline, symbol }] : [];
  }).sort((a, b) => b.at - a.at);
  for (const { r, at, headline, symbol } of read) {
    const key = headline.toLowerCase(), n = count.get(symbol) ?? 0;
    if (ROUTINE.test(headline) || seen.has(key) || n >= PER_COMPANY) continue;
    seen.add(key);
    count.set(symbol, n + 1);
    out.push({ id: typeof r.id === "number" ? r.id : 0, symbols: [symbol], headline: headline.slice(0, 300), from: typeof r.source === "string" ? r.source.slice(0, 40) : "",
      url: typeof r.url === "string" && r.url.startsWith("https://") ? r.url : null, created_at: new Date(at).toISOString() });
    if (out.length === MAX_ITEMS) break;
  }
  return out;
}

const answer = (c: Cache, t: number): Answer =>
  c.good && t - c.good.at <= KEEP_MS ? { available: true, as_of: new Date(c.good.at).toISOString(), items: c.good.items } : NONE;

async function read(c: Cache, t: number, f: Fetch, keyId: string, secret: string): Promise<void> {
  try {
    const r = await f(newsUrl(t), { method: "GET", signal: AbortSignal.timeout(TIMEOUT_MS),
      headers: { "APCA-API-KEY-ID": keyId, "APCA-API-SECRET-KEY": secret, Accept: "application/json" } });
    if (!r.ok) throw new HttpError(r.status);
    c.good = { at: t, items: storiesOf(await r.json(), t) };
  } catch (e) { console.warn("news: read failed", why(e)); }
}

function news(c: Cache, f: Fetch, keyId: string, secret: string, clock: () => number): Promise<Answer> {
  if (c.flight) return c.flight;
  const t = clock();
  if (t - c.called < MIN_GAP_MS) return Promise.resolve(answer(c, t));
  c.called = t;
  c.flight = read(c, t, f, keyId, secret).then(() => { c.flight = null; return answer(c, clock()); });
  return c.flight;
}

async function ownerCheck(url: string, key: string, auth: string, f: Fetch): Promise<void> {
  const r = await f(`${url.replace(/\/$/, "")}/rest/v1/rpc/kb_me`, { method: "POST", signal: AbortSignal.timeout(TIMEOUT_MS),
    headers: { apikey: key, Authorization: auth, "Content-Type": "application/json" }, body: "{}" });
  const body = obj(await r.json().catch(() => null));
  if (!r.ok) throw new RpcError(r.status, String(body?.code ?? ""));
  if (body?.owner !== true) throw new RpcError(403, "42501");
}

export async function handle(req: Request, env: Env, fetchFn: Fetch = fetch, clock: () => number = Date.now, cache: Cache = CACHE): Promise<Response> {
  if (req.method !== "GET") return json({ error: "method not allowed" }, 405);
  const auth = req.headers.get("authorization") ?? "";
  if (!/^Bearer [\w.-]+$/.test(auth)) return json({ error: "sign in first" }, 401);
  const url = env.SUPABASE_URL ?? env.VITE_SUPABASE_URL, key = env.SUPABASE_PUBLISHABLE_KEY ?? env.VITE_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return json(NONE);
  try { await ownerCheck(url, key, auth, fetchFn); } catch (e) {
    if (e instanceof RpcError && e.status === 401) return json({ error: "sign in first" }, 401);
    if (e instanceof RpcError && (e.status === 403 || e.code === "42501")) return json({ error: "not authorised" }, 403);
    console.error("news: owner check failed", why(e));
    return json({ error: "the database could not be read" }, 502);
  }
  const keyId = env.ALPACA_DATA_KEY, secret = env.ALPACA_DATA_SECRET;
  if (!keyId || !secret) return json(NONE);
  return json(await news(cache, fetchFn, keyId, secret, clock));
}

export async function GET(request: Request): Promise<Response> {
  return handle(request, process.env);
}
