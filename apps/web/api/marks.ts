// GET /api/marks — what the paper run holds and each stock's price now, so the dashboard can mark the book between
// two closes (stakeholder, 19 Nov 2026: "why the amounts on the dashboard are not updating in realtime").
//
// 1. Owner only. The caller's own Supabase session and the publishable key (no service-role key exists) ask who the
//    caller is, kb_me (migration 0045: a few index lookups, no run data), before anything else, on every request:
//    anyone whose answer is not owner true gets 403, a session that is not valid 401, and nothing else is read.
//    (#723, audit 2 8.5: until then this was kb_runs, which reads and returns every run row only to be thrown away.)
//    If kb_me is missing (a database before 0045: PostgREST 404) the check falls back to kb_runs, as before.
// 2. No ALPACA_DATA_KEY / ALPACA_DATA_SECRET here (preview deployments, local dev): {available: false}. Nothing is
//    read. #835 (audit 3 O-3 / O-12): this is the DATA pair of the second, empty paper account (data.env). Alpaca paper
//    keys cannot be scoped, so a pair that can read the real run's positions can also trade it: the trading pair is
//    never read here (ALPACA_API_KEY / ALPACA_SECRET are not names this file knows), and nothing of the trading
//    account is asked. docs/ops/secrets.md, "Vercel's keys".
// 3. Otherwise two reads, in this order, under one deadline (4 s for both):
//    a. what the run holds, from the database with the caller's own session (owner-only RPCs, as the page itself
//       reads them): kb_runs for the newest paper run that is running or paused, then kb_book for its latest booked
//       session, the shares summed per stock across rules. No such run: nothing held. The engine writes that book
//       after every booked fill ("positions_rewritten"), so a fill since the close is in it once booked.
//    b. one GET on the free IEX feed of the data host: the snapshots of the held stocks and SPY together
//       (data /v2/stocks/snapshots?symbols=...&feed=iex). Each stock's price is its last IEX trade, its previous close
//       the close of the latest daily bar of a session BEFORE that trade's session (ET), as for SPY (stakeholder,
//       24 Nov 2026: Home moves the S&P 500 side of "Ahead of / Behind the S&P 500" with the pot). A held stock the
//       snapshot does not answer fails the positions answer: a list with a holding missing would look like a book
//       that matches when it does not. SPY is optional: a SPY it cannot read leaves the positions answer as it is,
//       with the last SPY read kept (its own as_of says how old it is) or null.
// 4. Each instance of this function calls upstream at most once in 10 seconds, whatever happens: requests inside that
//    window get the last answer from memory, requests that arrive together share one call, and a failed or timed-out
//    read is not tried again until the window is over. After a failure the last good answer is served, with its own
//    as_of, for at most 30 seconds; the page stops calling it live at the same age. (The data host's budget is the
//    `alpaca` budget of config/sources.yaml; this is one call in 10 s per instance, half of what it was.)
// The answer is {available, as_of, positions: [{symbol, qty, price, prev_close, as_of, prev_session}], spy: {price, as_of,
// prev_close, prev_session} | null} and nothing else: no account number, no cost, no key. spy.as_of is the time of SPY's last IEX
// trade (not of the read), so the page can apply its 30 s rule to the price itself; W6-5 (#1579): each position's as_of
// and prev_session are the same for that stock, so a halted or quiet stock, or one with no trade yet today, is never live; prev_session lets the page check
// SPY's close is the very close its S&P 500 line ends at (a holiday, a weekend, a missing close: it is not, and the page
// says "at last close" instead). This file cannot place, change or cancel anything at the broker: it sends Alpaca a GET
// to one fixed address of the data host and holds no other. Keys are read from the environment only and never logged
// or returned.

declare const process: { env: Record<string, string | undefined> };

type Env = Record<string, string | undefined>;
type Fetch = typeof fetch;
type Obj = Record<string, unknown>;

export const DATA_URL = "https://data.alpaca.markets";
/** Snapshots on the free IEX feed (SIP is only for data >= 15 min old): the held stocks and SPY in one call. */
export const SNAPSHOTS_URL = `${DATA_URL}/v2/stocks/snapshots`;
/** At most one upstream call per instance in this many milliseconds. */
export const MIN_GAP_MS = 10_000;
/** The owner check is given up after this long, and so are the two reads of a window together. */
export const TIMEOUT_MS = 4_000;
/** A last good answer older than this is not served any more. */
export const KEEP_MS = 30_000;
/** More held stocks than this is not a book this run can have (#862: 60 to 100 names): it is not read. */
export const MAX_HELD = 300;
/** The paper runs whose book is held now. */
const LIVE = new Set(["running", "paused"]);

/** W6-5 (#1579): `as_of` is the stock's own last IEX trade (not the read), `prev_session` the session `prev_close` closed. */
export interface Mark { symbol: string; qty: number; price: number; prev_close: number | null; as_of: string; prev_session: string | null }
export interface Spy { price: number; as_of: string; prev_close: number | null; prev_session: string | null }
export interface Answer { available: boolean; as_of: string | null; positions: Mark[]; spy?: Spy | null }
/** One instance's memory: when upstream was last called, the last good answer, the last good SPY, and the call under way. */
export interface Cache { called: number; good: { at: number; positions: Mark[] } | null; spy: Spy | null; flight: Promise<Answer> | null }
export const newCache = (): Cache => ({ called: -Infinity, good: null, spy: null, flight: null });
// X7-7 (#1681): one cache per caller (the `sub` of the session token), as api/extended.ts: inside the 10 s window an
// answer is only ever given back to the account it was read for. Copied, not imported (one file per function).
export const MAX_CALLERS = 16;
const CACHES = new Map<string, Cache>();
export function cacheFor(auth: string, caches: Map<string, Cache> = CACHES): Cache {
  let id = auth;
  try {
    const sub = (JSON.parse(atob(auth.replace(/^Bearer /, "").split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))) as Record<string, unknown>).sub;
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

const NONE: Answer = { available: false, as_of: null, positions: [] };
const SYMBOL = /^[A-Z0-9][A-Z0-9./]{0,11}$/;

class HttpError extends Error { constructor(public status: number) { super(`HTTP ${status}`); this.name = "HttpError"; } }
class Unreadable extends Error { constructor() { super("unexpected answer"); this.name = "Unreadable"; } }
class TimedOut extends Error { constructor() { super("timed out"); this.name = "TimedOut"; } }
class RpcError extends Error { constructor(public status: number, public code: string) { super(`rpc ${status} ${code}`); this.name = "RpcError"; } }

const obj = (v: unknown): Obj | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Obj) : null);
const num = (v: unknown): number => (typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN);
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });

const etDay = (t: number) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(t);

/** One stock's snapshot -> its last trade and the close before that trade's session, or Unreadable. The close is the
 *  newer of dailyBar and prevDailyBar whose ET session is before the trade's: before the first IEX trade of a day
 *  dailyBar is still the last session's, after it the day's own. No such bar: prev_close and prev_session are null. */
export function spyOf(body: unknown): Spy {
  const b = obj(body), trade = obj(b?.latestTrade), price = num(trade?.p), ts = typeof trade?.t === "string" ? Date.parse(trade.t) : NaN;
  if (!Number.isFinite(price) || price <= 0 || !Number.isFinite(ts)) throw new Unreadable();
  const day = etDay(ts);
  let prev: { c: number; session: string } | null = null;
  for (const bar of [obj(b?.dailyBar), obj(b?.prevDailyBar)]) {
    const c = num(bar?.c), t = typeof bar?.t === "string" ? Date.parse(bar.t) : NaN;
    if (!Number.isFinite(c) || c <= 0 || !Number.isFinite(t)) continue;
    const session = etDay(t);
    if (session < day && (!prev || session > prev.session)) prev = { c, session };
  }
  return { price, as_of: new Date(ts).toISOString(), prev_close: prev?.c ?? null, prev_session: prev?.session ?? null };
}

/** The address of the one Alpaca read: the snapshots of `symbols` (checked tickers) on the IEX feed. */
export const snapshotsUrl = (symbols: string[]) => `${SNAPSHOTS_URL}?symbols=${symbols.map(encodeURIComponent).join(",")}&feed=iex`;

/** The only way this file talks to Alpaca: a GET of the snapshots address, with the data pair. */
async function alpacaGet(f: Fetch, symbols: string[], keyId: string, secret: string, signal: AbortSignal): Promise<unknown> {
  const url = snapshotsUrl(symbols);
  const r = await f(url, { method: "GET", signal,
    headers: { "APCA-API-KEY-ID": keyId, "APCA-API-SECRET-KEY": secret, Accept: "application/json" } });
  if (!r.ok) throw new HttpError(r.status);
  return r.json().catch(() => null);
}

/** An RPC with the caller's own session; its answer, or RpcError when the database refuses or cannot be read. */
async function rpc(url: string, key: string, auth: string, f: Fetch, fn: string, args: Obj, signal: AbortSignal): Promise<unknown> {
  const r = await f(`${url.replace(/\/$/, "")}/rest/v1/rpc/${fn}`, { method: "POST", signal,
    headers: { apikey: key, Authorization: auth, "Content-Type": "application/json" }, body: JSON.stringify(args) });
  if (r.ok) return r.json().catch(() => null);
  const body = obj(await r.json().catch(() => null));
  throw new RpcError(r.status, String(body?.code ?? ""));
}

/** What the run holds now: the newest paper run that is running or paused (kb_runs), and its latest booked session's
 *  positions (kb_book), shares summed per stock. No such run: nothing. A row it cannot read fails the whole read. */
async function held(db: Db, f: Fetch, signal: AbortSignal): Promise<Map<string, number>> {
  const runs = await rpc(db.url, db.key, db.auth, f, "kb_runs", {}, signal);
  if (!Array.isArray(runs)) throw new Unreadable();
  let run: number | null = null;
  for (const r of runs) {
    const o = obj(r), id = o?.id;
    if (o?.kind === "paper" && typeof o.status === "string" && LIVE.has(o.status) && typeof id === "number" && Number.isSafeInteger(id) && (run === null || id > run)) run = id;
  }
  const out = new Map<string, number>();
  if (run === null) return out;
  const book = obj(await rpc(db.url, db.key, db.auth, f, "kb_book", { p_run: run, p_session: null }, signal));
  if (!book || !Array.isArray(book.positions)) throw new Unreadable();
  for (const p of book.positions) {
    const o = obj(p), symbol = o?.symbol, qty = num(o?.qty);
    if (typeof symbol !== "string" || !SYMBOL.test(symbol) || !Number.isFinite(qty)) throw new Unreadable();
    out.set(symbol, (out.get(symbol) ?? 0) + qty);
  }
  for (const [s, q] of out) if (Math.abs(q) < 1e-9) out.delete(s);
  if (out.size > MAX_HELD) throw new Unreadable();
  return out;
}

/** The held stocks priced from the snapshots: every one must be there, or the answer fails. */
function priced(hold: Map<string, number>, snaps: Obj): Mark[] {
  return [...hold].map(([symbol, qty]) => {
    const s = spyOf(snaps[symbol]);
    return { symbol, qty, price: s.price, prev_close: s.prev_close, as_of: s.as_of, prev_session: s.prev_session };
  });
}

const why = (e: unknown) => (e instanceof HttpError ? `HTTP ${e.status}` : e instanceof RpcError ? e.message : e instanceof Error ? e.name : "error");

/** The last good answer while it is young enough, else unavailable. */
const answer = (c: Cache, t: number): Answer =>
  c.good && t - c.good.at <= KEEP_MS ? { available: true, as_of: new Date(c.good.at).toISOString(), positions: c.good.positions, spy: c.spy } : NONE;

interface Db { url: string; key: string; auth: string }

/** One window's reads: the book from the database, then one snapshots GET, both inside TIMEOUT_MS. */
async function read(c: Cache, t: number, db: Db, f: Fetch, keyId: string, secret: string): Promise<void> {
  const stop = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, no) => { timer = setTimeout(() => { stop.abort(); no(new TimedOut()); }, TIMEOUT_MS); });
  try {
    await Promise.race([late, (async () => {
      let hold: Map<string, number> | null = null;
      try { hold = await held(db, f, stop.signal); } catch (e) { console.warn("marks: book read failed", why(e)); }
      const symbols = [...new Set(["SPY", ...(hold ? hold.keys() : [])])];
      const snaps = obj(await alpacaGet(f, symbols, keyId, secret, stop.signal));
      try { c.spy = spyOf(snaps?.SPY); } catch (e) { console.warn("marks: SPY read failed", why(e)); }
      if (!hold) return;
      if (!snaps) throw new Unreadable();
      c.good = { at: t, positions: priced(hold, snaps) };
    })()]);
  } catch (e) {
    console.warn("marks: read failed", why(e));
  } finally { clearTimeout(timer); }
}

/** At most one upstream call per MIN_GAP_MS: the call under way is shared, and inside the window the cache answers. */
function marks(c: Cache, db: Db, f: Fetch, keyId: string, secret: string, clock: () => number): Promise<Answer> {
  if (c.flight) return c.flight;
  const t = clock();
  if (t - c.called < MIN_GAP_MS) return Promise.resolve(answer(c, t));
  c.called = t;
  c.flight = read(c, t, db, f, keyId, secret).then(() => { c.flight = null; return answer(c, clock()); });
  return c.flight;
}

/** The owner check: kb_me's `owner` must be exactly true (anything else is 403). kb_me missing (404): kb_runs, which
 *  refuses a non-owner itself (42501); its answer is not used. 4 s at most, so the check and the reads together stay
 *  inside the function's 10 s (vercel.json). */
async function ownerCheck(db: Db, f: Fetch): Promise<void> {
  const signal = AbortSignal.timeout(TIMEOUT_MS);
  let me: unknown;
  try { me = await rpc(db.url, db.key, db.auth, f, "kb_me", {}, signal); } catch (e) {
    if (e instanceof RpcError && e.status === 404) { await rpc(db.url, db.key, db.auth, f, "kb_runs", {}, signal); return; }
    throw e;
  }
  if (obj(me)?.owner !== true) throw new RpcError(403, "42501");
}

export async function handle(req: Request, env: Env, fetchFn: Fetch = fetch, clock: () => number = Date.now, cache?: Cache): Promise<Response> {
  if (req.method !== "GET") return json({ error: "method not allowed" }, 405);
  const auth = req.headers.get("authorization") ?? "";
  if (!/^Bearer [\w.-]+$/.test(auth)) return json({ error: "sign in first" }, 401);
  const url = env.SUPABASE_URL ?? env.VITE_SUPABASE_URL, key = env.SUPABASE_PUBLISHABLE_KEY ?? env.VITE_SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return json(NONE);
  const db: Db = { url, key, auth };

  // 1. owner only, before anything else is read, the cache included
  try { await ownerCheck(db, fetchFn); } catch (e) {
    if (e instanceof RpcError && e.status === 401) return json({ error: "sign in first" }, 401);
    if (e instanceof RpcError && (e.status === 403 || e.code === "42501")) return json({ error: "not authorised" }, 403);
    console.error("marks: owner check failed", e instanceof RpcError ? e.message : e instanceof Error ? e.name : "error");
    return json({ error: "the database could not be read" }, 502);
  }

  // 2. no data pair here: nothing is read
  const keyId = env.ALPACA_DATA_KEY, secret = env.ALPACA_DATA_SECRET;
  if (!keyId || !secret) return json(NONE);

  // 3. and 4. the book and one GET, at most once in 10 seconds
  return json(await marks(cache ?? cacheFor(auth), db, fetchFn, keyId, secret, clock));
}

export async function GET(request: Request): Promise<Response> {
  return handle(request, process.env);
}
