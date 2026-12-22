// GET /api/extended — #1070 (owner, 7 Dec 2026): the held stocks' latest extended-hours trade, so Home and Positions can
// show a clearly separate "Pre-market / After hours / Overnight" price beside the booked figures. It is shown, never
// booked: the pot stays valued at the official 16:00 ET close (kb_book), and nothing here is written anywhere or read by
// the engine. The live relay (scripts/price_stream.py) streams IEX only, and only while Alpaca's clock is open; IEX
// carries no extended session. Alpaca's SIP feed carries pre-market, after hours and the 23/5 overnight session.
//
// 1. Owner only, as api/marks.ts: the caller's own Supabase session asks kb_me (fallback kb_runs) before anything else.
// 2. Only outside the regular session (api/_extsession.ts extWindow): inside it, or on a weekend, the answer is
//    {available: true, window: null, prints: []} and nothing else is read.
// 3. What the run holds comes from the database with the caller's session (as api/marks.ts after #1023): the newest
//    paper run that is running or paused (kb_runs) and its latest booked session (kb_book). The broker's positions are
//    never asked for.
// 4. Their prices: ONE GET of data.alpaca.markets/v2/stocks/snapshots?symbols=...&feed=sip, each stock's latestTrade.
//    A subscription that does not cover recent SIP data answers 403: then feed=delayed_sip (SIP 15 minutes late, which
//    the free plan allows) is asked once in the same window, and for the next hour only that. The answer says which
//    feed, so the page can say "15 min delayed".
// 5. Gentle: each instance calls upstream at most once in 60 s (MIN_GAP_MS), whatever happens; calls that arrive
//    together share one; a failure is not retried inside the window, and the last good answer is served for 3 minutes.
// 6. #1269 D4-9 (audit 4, for area W): a latest trade is shown only when it belongs to the window it is labelled with
//    (its time at or after the window's start, and not in the future) and its sale conditions make it a priced trade
//    (EXCLUDED_CONDITIONS: corrections, out-of-sequence, average-price, derivatively priced, official open/close and the
//    like are left out). A stock whose latest trade is the regular session's last print simply has no print now.
//    The cache is one per caller (the session's user id), so two signed-in owners never share each other's answer.
// Keys: #835 — every Vercel route reads only the data pair of the second, empty paper account (ALPACA_DATA_KEY /
// ALPACA_DATA_SECRET), never the trading pair of the real paper run. Without the data pair the answer is
// {available: false} and Alpaca is not asked (the page then hides the line). It sends Alpaca a GET to one fixed address
// of the data host and holds no other: it cannot place, change or cancel anything. Keys come from the environment only and are never logged or returned.
// The answer: {available, as_of, window, feed, prints: [{symbol, price, at}]}: no quantity, no cost, no account.
import { type ExtSession, etParts, extWindow } from "./_extsession.js";
import { closeMin, isTradingDay } from "../src/lib/nyse.js";

/** W6-35 (#1599): the window now by the NYSE calendar, as the page decides it (lib/extended.extNow): after hours start
 *  at the day's own close (13:00 ET on an early close), and a weekday holiday has no pre-market or after hours. */
export function windowNow(t: number): ExtSession | null {
  const { date } = etParts(t);
  const w = extWindow(t, closeMin(date));
  return w !== "overnight" && !isTradingDay(date) ? null : w;
}

declare const process: { env: Record<string, string | undefined> };

type Env = Record<string, string | undefined>;
type Fetch = typeof fetch;
type Obj = Record<string, unknown>;

export const SNAPSHOTS_URL = "https://data.alpaca.markets/v2/stocks/snapshots";
export type Feed = "sip" | "delayed_sip";
/** At most one upstream read per instance in this many milliseconds (#1070: about a minute; be gentle). */
export const MIN_GAP_MS = 60_000;
/** The owner check, and the two reads of a window together, are given up after this long. */
export const TIMEOUT_MS = 4_000;
/** A last good answer older than this is not served any more. */
export const KEEP_MS = 180_000;
/** After a 403 on feed=sip, only delayed_sip is asked for this long. */
export const SIP_REFUSED_MS = 3_600_000;
export const MAX_HELD = 300;
const LIVE = new Set(["running", "paused"]);

export interface Print { symbol: string; price: number; at: string }
export interface Answer { available: boolean; as_of: string | null; window: ExtSession | null; feed: Feed | null; prints: Print[] }
export interface Cache { called: number; good: { at: number; feed: Feed; prints: Print[] } | null; sipRefusedUntil: number; flight: Promise<Answer> | null }
export const newCache = (): Cache => ({ called: -Infinity, good: null, sipRefusedUntil: -Infinity, flight: null });
/** #1269 D4-9: one cache per caller (the user id of the session), at most MAX_CALLERS of them per instance. */
export const MAX_CALLERS = 16;
const CACHES = new Map<string, Cache>();

/** The caller's cache: by the `sub` of the session token (the database has already said this caller is the owner). */
export function cacheFor(auth: string, caches: Map<string, Cache> = CACHES): Cache {
  let id = auth;
  try {
    const sub = (JSON.parse(atob(auth.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))) as Obj).sub;
    if (typeof sub === "string" && sub) id = `sub:${sub}`;
  } catch { /* not a readable token: the token itself is the key */ }
  let c = caches.get(id);
  if (!c) {
    if (caches.size >= MAX_CALLERS) caches.delete(caches.keys().next().value as string);
    c = newCache();
    caches.set(id, c);
  }
  return c;
}

/** #1269 D4-9: sale conditions (CTA/UTP codes, as Alpaca gives them) that do not make a print a price to show:
 *  average price (B, W), cash (C), bunched sold (G), price variation (H), market center official close/open (M, Q),
 *  next day (N), prior reference (P), seller (R), stock option (V), sold out of sequence (Z, U), derivatively priced
 *  (4), qualified contingent (7), corrected consolidated close (9). Form T ("T") and odd lots ("I") are extended-hours
 *  trades and are kept. */
export const EXCLUDED_CONDITIONS: ReadonlySet<string> = new Set(["B", "C", "G", "H", "M", "N", "P", "Q", "R", "U", "V", "W", "Z", "4", "7", "9"]);
/** A trade time this far after the clock is still accepted (clock skew); later is not read. */
export const FUTURE_SLACK_MS = 60_000;

/** The start (ms) of the extended window `t` falls in: pre 04:00 ET, after hours the close, overnight 20:00 ET (the
 *  evening before when it is past midnight). Null outside every window. On the two nights a year the clocks change,
 *  the overnight start may be an hour off (later prints are still kept). */
export function windowStart(t: number, close = 16 * 60): number | null {
  const w = extWindow(t, close);
  if (w === null) return null;
  const { min } = etParts(t);
  const from = w === "pre" ? 4 * 60 : w === "after" ? close : min >= 20 * 60 ? 20 * 60 : 20 * 60 - 24 * 60;
  return t - (t % 60_000) - (min - from) * 60_000;
}

const NONE: Answer = { available: false, as_of: null, window: null, feed: null, prints: [] };
const SYMBOL = /^[A-Z0-9][A-Z0-9./]{0,11}$/;

class HttpError extends Error { constructor(public status: number) { super(`HTTP ${status}`); this.name = "HttpError"; } }
class Unreadable extends Error { constructor() { super("unexpected answer"); this.name = "Unreadable"; } }
class TimedOut extends Error { constructor() { super("timed out"); this.name = "TimedOut"; } }
class RpcError extends Error { constructor(public status: number, public code: string) { super(`rpc ${status} ${code}`); this.name = "RpcError"; } }

const obj = (v: unknown): Obj | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : null);
const num = (v: unknown): number => (typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN);
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });
const why = (e: unknown) => (e instanceof HttpError ? `HTTP ${e.status}` : e instanceof RpcError ? e.message : e instanceof Error ? e.name : "error");

/** The one address this file sends to Alpaca. */
export const snapshotsUrl = (symbols: string[], feed: Feed) => `${SNAPSHOTS_URL}?symbols=${symbols.map(encodeURIComponent).join(",")}&feed=${feed}`;

interface Db { url: string; key: string; auth: string }

async function rpc(db: Db, f: Fetch, fn: string, args: Obj, signal: AbortSignal): Promise<unknown> {
  const r = await f(`${db.url.replace(/\/$/, "")}/rest/v1/rpc/${fn}`, { method: "POST", signal,
    headers: { apikey: db.key, Authorization: db.auth, "Content-Type": "application/json" }, body: JSON.stringify(args) });
  if (r.ok) return r.json().catch(() => null);
  const body = obj(await r.json().catch(() => null));
  throw new RpcError(r.status, String(body?.code ?? ""));
}

/** The held stocks of the newest running or paused paper run's latest booked session. No such run: none. */
export async function heldSymbols(db: Db, f: Fetch, signal: AbortSignal): Promise<string[]> {
  const runs = await rpc(db, f, "kb_runs", {}, signal);
  if (!Array.isArray(runs)) throw new Unreadable();
  let run: number | null = null;
  for (const r of runs) {
    const o = obj(r), id = o?.id;
    if (o?.kind === "paper" && typeof o.status === "string" && LIVE.has(o.status) && typeof id === "number" && Number.isSafeInteger(id) && (run === null || id > run)) run = id;
  }
  if (run === null) return [];
  const book = obj(await rpc(db, f, "kb_book", { p_run: run, p_session: null }, signal));
  if (!book || !Array.isArray(book.positions)) throw new Unreadable();
  const qty = new Map<string, number>();
  for (const p of book.positions) {
    const o = obj(p), symbol = o?.symbol, q = num(o?.qty);
    if (typeof symbol !== "string" || !SYMBOL.test(symbol) || !Number.isFinite(q)) throw new Unreadable();
    qty.set(symbol, (qty.get(symbol) ?? 0) + q);
  }
  const out = [...qty].filter(([, q]) => Math.abs(q) > 1e-9).map(([s]) => s).sort();
  if (out.length > MAX_HELD) throw new Unreadable();
  return out;
}

/** The snapshots answer -> each held stock's latest trade. A stock without a readable trade is left out (it simply has
 *  no print to show); a body that is not an object is Unreadable. #1269 D4-9: with `since` (the window's start) and
 *  `now`, a trade before the window, in the future or with an excluded sale condition is left out too. */
export function printsOf(body: unknown, symbols: string[], since?: number | null, now?: number): Print[] {
  const b = obj(body);
  if (!b) throw new Unreadable();
  const out: Print[] = [];
  for (const s of symbols) {
    const t = obj(obj(b[s])?.latestTrade), price = num(t?.p), at = typeof t?.t === "string" ? Date.parse(t.t) : NaN;
    if (!(Number.isFinite(price) && price > 0 && Number.isFinite(at))) continue;
    if (since !== undefined && (since === null || at < since)) continue;
    if (now !== undefined && at > now + FUTURE_SLACK_MS) continue;
    const cond = Array.isArray(t?.c) ? t.c : [];
    if (cond.some((x) => typeof x === "string" && EXCLUDED_CONDITIONS.has(x.trim()))) continue;
    out.push({ symbol: s, price, at: new Date(at).toISOString() });
  }
  return out;
}

async function snapshots(f: Fetch, symbols: string[], feed: Feed, keyId: string, secret: string, signal: AbortSignal): Promise<unknown> {
  const r = await f(snapshotsUrl(symbols, feed), { method: "GET", signal,
    headers: { "APCA-API-KEY-ID": keyId, "APCA-API-SECRET-KEY": secret, Accept: "application/json" } });
  if (!r.ok) throw new HttpError(r.status);
  return r.json().catch(() => null);
}

const answer = (c: Cache, t: number, window: ExtSession): Answer =>
  c.good && t - c.good.at <= KEEP_MS
    ? { available: true, as_of: new Date(c.good.at).toISOString(), window, feed: c.good.feed, prints: c.good.prints }
    : { ...NONE, available: false, window };

async function read(c: Cache, t: number, db: Db, f: Fetch, keyId: string, secret: string): Promise<void> {
  const stop = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, no) => { timer = setTimeout(() => { stop.abort(); no(new TimedOut()); }, TIMEOUT_MS); });
  try {
    await Promise.race([late, (async () => {
      const symbols = await heldSymbols(db, f, stop.signal);
      if (!symbols.length) { c.good = { at: t, feed: t < c.sipRefusedUntil ? "delayed_sip" : "sip", prints: [] }; return; }
      let feed: Feed = t < c.sipRefusedUntil ? "delayed_sip" : "sip";
      let body: unknown;
      try { body = await snapshots(f, symbols, feed, keyId, secret, stop.signal); } catch (e) {
        if (!(feed === "sip" && e instanceof HttpError && e.status === 403)) throw e;
        c.sipRefusedUntil = t + SIP_REFUSED_MS; // the subscription does not cover recent SIP data
        feed = "delayed_sip";
        body = await snapshots(f, symbols, feed, keyId, secret, stop.signal);
      }
      c.good = { at: t, feed, prints: printsOf(body, symbols, windowStart(t, closeMin(etParts(t).date)), t) };
    })()]);
  } catch (e) {
    console.warn("extended: read failed", why(e));
  } finally { clearTimeout(timer); }
}

function extended(c: Cache, db: Db, f: Fetch, keyId: string, secret: string, clock: () => number, window: ExtSession): Promise<Answer> {
  if (c.flight) return c.flight;
  const t = clock();
  if (t - c.called < MIN_GAP_MS) return Promise.resolve(answer(c, t, window));
  c.called = t;
  c.flight = read(c, t, db, f, keyId, secret).then(() => { c.flight = null; return answer(c, clock(), window); });
  return c.flight;
}

async function ownerCheck(db: Db, f: Fetch): Promise<void> {
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  let me: unknown;
  try { me = await rpc(db, f, "kb_me", {}, signal); } catch (e) {
    if (e instanceof RpcError && e.status === 404) { await rpc(db, f, "kb_runs", {}, signal); return; }
    throw e;
  }
  if (obj(me)?.owner !== true) throw new RpcError(403, "42501");
}

/** #835's data pair only (the second, empty paper account). Not set: null, and the route answers "unavailable". */
function keys(env: Env): { keyId: string; secret: string } | null {
  const keyId = env.ALPACA_DATA_KEY, secret = env.ALPACA_DATA_SECRET;
  return keyId && secret ? { keyId, secret } : null;
}

export async function handle(req: Request, env: Env, fetchFn: Fetch = fetch, clock: () => number = Date.now, cache?: Cache): Promise<Response> {
  if (req.method !== "GET") return json({ error: "method not allowed" }, 405);
  const auth = req.headers.get("authorization") ?? "";
  if (!/^Bearer [\w.-]+$/.test(auth)) return json({ error: "sign in first" }, 401);
  const url = env.SUPABASE_URL ?? env.VITE_SUPABASE_URL, key = env.SUPABASE_PUBLISHABLE_KEY ?? env.VITE_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return json(NONE);
  const db: Db = { url, key, auth };

  try { await ownerCheck(db, fetchFn); } catch (e) {
    if (e instanceof RpcError && e.status === 401) return json({ error: "sign in first" }, 401);
    if (e instanceof RpcError && (e.status === 403 || e.code === "42501")) return json({ error: "not authorised" }, 403);
    console.error("extended: owner check failed", why(e));
    return json({ error: "the database could not be read" }, 502);
  }

  const window = windowNow(clock());
  if (window === null) return json({ ...NONE, available: true });
  const k = keys(env);
  if (!k) return json(NONE);
  return json(await extended(cache ?? cacheFor(auth), db, fetchFn, k.keyId, k.secret, clock, window));
}

export async function GET(request: Request): Promise<Response> {
  return handle(request, process.env);
}
