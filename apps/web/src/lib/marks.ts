// Live marks (stakeholder, 19 Nov 2026: "why the amounts on the dashboard are not updating in realtime").
// The book (kb_book) is booked once per close, and the engine's minute ledger carries one figure for the whole run. In
// between, /api/marks (api/marks.ts) reads what the paper account holds and each stock's price now. The page uses those
// prices ONLY when the account holds exactly the book: the same stocks, the same share counts, no trade today, prices
// not older than 30 s. Then
//   live pot = the last close's equity + the sum over the book of shares x (price now - the close mark)
//   today    = live pot - the last close
// Anything else (the function unavailable or stale, a fill since the close, a count that differs, the market closed)
// falls back to what potNow does (the engine's minute ledger, else the booked close) for the pot and to the close marks
// for the rows. A number never mixes the two sources. Pure: unit-tested in marks.test.ts.
//
// The S&P 500 side (stakeholder, 24 Nov 2026: "Ahead of / Behind the S&P 500 by $X" and the chart legend did not move
// during the session). The same answer carries SPY's last IEX trade and the close before it (api/marks.ts). While the
// pot is live (fresh "live" or "engine") and that trade is at most 30 s old (STALE_MS, the prices' own rule) and its
// previous close is the very session the S&P 500 line ends at, the live point's SPY is
//   that close's SPY value x (SPY now / SPY's previous close)
// so the hero's gap, the chart's last S&P point and its legend move together (homeLine). Otherwise the live point's SPY
// stays at the last close, as before, and the page says so: "at last close" (vsSpyText, PotChart's legend).
//
// The same amount in SPY (#719, audit 2 8.1): the line above compares the pot with SPY fully invested, while the pot
// holds only a capped share of itself in stocks, the rest in cash. Beside it, Home shows SPY held at the pot's own invested share
// each day (lib/book.mtmCurve, gate v3's exposure-matched SPY): "Ahead of / Behind the same amount in SPY by $X"
// (vsSameText). Its live point follows the same rule as the S&P 500 side: SPY now only when spyFactor allows it,
// scaled by the last close's invested share; else the last close, and the words say "at last close".
import type { Overview, Run } from "./api";
import type { Curve } from "./model";
import { money, etDay } from "./fmt";
import { type Book, type LiveMark, type PotNow, type SeriesPoint, heldBook, parseMinuteBook, potNow, sinceLabel, splitLike } from "./book";

/** Prices older than this are not live any more (three missed polls). */
export const STALE_MS = 30_000;
/** W6-5 (#1579): a held stock whose own last trade is older than this is shown with that trade's time, never as live. */
export const QUIET_MS = 5 * 60_000;

/** W6-5 (#1579): `at`, when the answer says it, is the stock's own last trade (this device's clock, measured on the
 *  server's clock as the answer's age is): a halted or quiet stock is as old as its last trade, not as the read.
 *  `prevSession`: the session `prevClose` closed. `quietAt`: set by liveBook when that trade is older than QUIET_MS
 *  (the row says "as of" its time). `closeOnly`: set by liveBook when the stock has not traded yet today (its price is
 *  the book's close mark, and it has no change today). */
export interface Mark { qty: number; price: number; prevClose: number | null; at?: number; prevSession?: string | null; quietAt?: number; closeOnly?: boolean }
/** `at`: when the poll's prices were read, on this device's clock (ms). `streamAt`: when streamed prices
 *  (lib/stream.ts) last replaced some of them; absent on the poll alone. */
export interface Marks { at: number; by: Record<string, Mark>; streamAt?: number; spy?: SpyMark | null }
/** SPY now (api/marks.ts `spy`). `at`: when the price was traded, on this device's clock (ms), measured on the server's
 *  clock as the poll's age is; `prevSession`: the ET session `prevClose` closed (null with it when unknown). */
export interface SpyMark { price: number; at: number; prevClose: number | null; prevSession: string | null }
export interface LiveBook extends Marks { pot: number; dayPnl: number; dayPct: number }
/** Where the pot on screen comes from: live prices, the engine's minute row, or a booked close. */
export type Fresh = { kind: "live"; at: number } | { kind: "engine"; at: number } | { kind: "close"; session: string };

const fin = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** The function's answer -> marks, or null when it is unavailable or not what api/marks.ts sends. `sent` is the
 *  answer's Date header: the prices' age is measured on the server's clock (Date less as_of) and counted back from
 *  `received`, so a device whose own clock is wrong still tells live from stale. */
export function parseMarks(raw: unknown, received = Date.now(), sent?: string | null): Marks | null {
  const r = raw as { available?: unknown; as_of?: unknown; positions?: unknown } | null;
  const asOf = typeof r?.as_of === "string" ? Date.parse(r.as_of) : NaN;
  if (r?.available !== true || !Number.isFinite(asOf) || !Array.isArray(r.positions)) return null;
  const by: Record<string, Mark> = {};
  const server = sent ? Date.parse(sent) : NaN;
  const back = (t: number) => (Number.isFinite(server) ? received - Math.max(0, server - t) : t);
  type Pos = { symbol?: unknown; qty?: unknown; price?: unknown; prev_close?: unknown; as_of?: unknown; prev_session?: unknown } | null;
  for (const p of r.positions as Pos[]) {
    if (!p || typeof p.symbol !== "string" || !fin(p.qty) || !fin(p.price) || p.symbol in by) return null;
    // W6-5: the stock's own trade time (absent from an older function: the read's time stands in, as before)
    const t = typeof p.as_of === "string" ? Date.parse(p.as_of) : NaN;
    by[p.symbol] = { qty: p.qty, price: p.price, prevClose: fin(p.prev_close) && p.prev_close > 0 ? p.prev_close : null,
      ...(Number.isFinite(t) ? { at: back(Math.min(t, asOf)) } : {}),
      ...(typeof p.prev_session === "string" && SESSION.test(p.prev_session) ? { prevSession: p.prev_session } : {}) };
  }
  const out: Marks = { at: back(asOf), by };
  const spy = parseSpy((r as { spy?: unknown }).spy);
  if (spy) out.spy = { ...spy, at: back(spy.at) };
  return out;
}

const SESSION = /^\d{4}-\d{2}-\d{2}$/;
/** The answer's `spy` -> a SpyMark on the server's clock, or null when absent or not what api/marks.ts sends. A
 *  previous close without its session (or the other way round) is no previous close: both are null then. */
export function parseSpy(raw: unknown): SpyMark | null {
  const s = raw as { price?: unknown; as_of?: unknown; prev_close?: unknown; prev_session?: unknown } | null;
  const at = typeof s?.as_of === "string" ? Date.parse(s.as_of) : NaN;
  if (!s || typeof s !== "object" || !fin(s.price) || s.price <= 0 || !Number.isFinite(at)) return null;
  const ok = fin(s.prev_close) && s.prev_close > 0 && typeof s.prev_session === "string" && SESSION.test(s.prev_session);
  return { price: s.price, at, prevClose: ok ? (s.prev_close as number) : null, prevSession: ok ? (s.prev_session as string) : null };
}

/** SPY's move since its previous close, as a factor, when it may be used against `close` (the session the S&P 500
 *  line ends at): fresh (STALE_MS, and not from the future by more than a second), and its previous close is that
 *  very session. Else null: the S&P 500 side stays at the last close. */
export function spyFactor(spy: SpyMark | null | undefined, close: string | undefined, now = Date.now()): number | null {
  if (!spy || !close || spy.prevClose === null || spy.prevSession !== close) return null;
  if (!(now - spy.at <= STALE_MS && now - spy.at >= -1_000) || !(spy.price > 0) || !(spy.prevClose > 0)) return null;
  return spy.price / spy.prevClose;
}

/** Where the S&P 500 side of the last point comes from: none (no live point: closes on both sides), live (SPY now),
 *  or close (a live pot against SPY's last close: the page says "at last close"). */
export type SpyAt = "none" | "live" | "close";

/** Home's line and its end, the one point the hero, "Ahead of / Behind the S&P 500" and the chart's legend all read.
 *  `c`: the booked closes (mtmCurve or curve); `p`: potLive's answer (null for a replay). While the pot is live (fresh
 *  "live" or "engine") the last point is today's, at the live pot, marked live, and its SPY moves with SPY now when
 *  spyFactor allows it, else holds the last close (spyAt "close"). A booked close of the same session as the line's
 *  last point gives that point the book's figure (the hero's), so the two never differ. Pure; `c` is not changed. */
export function homeLine(c: Curve[], p: Pick<PotNow, "pot"> & { fresh: Fresh | null } | null, spy: SpyMark | null | undefined,
  today: string, start: number, now = Date.now()): { curve: Curve[]; end: Curve | undefined; spyAt: SpyAt } {
  const curve = c.slice();
  const tail = curve.at(-1);
  const f = p?.fresh;
  if (p && f && f.kind !== "close") {
    // the engine's row can be of an earlier day (lib/book potNow: everything was sold, and that day's close is not booked)
    const day = f.kind === "engine" && etDay(f.at) < today ? etDay(f.at) : today;
    // the close the S&P 500 line ends at: the last point before that day (its own point is replaced below)
    const close = tail?.session === day ? curve.at(-2) : tail;
    const k = close && close.session < day ? spyFactor(spy, close.session, now) : null;
    const base = tail?.session === day ? tail.spy : tail?.spy ?? start;
    // #719: the matched line moves by the last close's invested share of SPY's move, under the same rule (k)
    const baseM = tail?.spyMatched;
    const same = k !== null && close!.spyMatched !== undefined ? close!.spyMatched * (1 + (close!.exposure ?? 0) * (k - 1)) : baseM;
    const point: Curve = { session: day, pot: p.pot, spy: k !== null ? close!.spy * k : base, live: day === today, ...(k !== null ? {} : { spyClose: true }),
      ...(same !== undefined ? { spyMatched: same } : {}), ...(close?.spyGap ? { spyGap: close.spyGap } : {}) };
    if (tail?.session === day) curve[curve.length - 1] = point;
    else curve.push(point);
    return { curve, end: point, spyAt: k !== null ? "live" : "close" };
  }
  if (p && f?.kind === "close" && tail?.session === f.session && tail.pot !== p.pot) curve[curve.length - 1] = { ...tail, pot: p.pot };
  return { curve, end: curve.at(-1), spyAt: "none" };
}

/** W6-6 (#1580): "S&P 500 not known for 2 days (counted as unchanged)", or null when every session has SPY's return. */
export function spyGapText(gap: number | undefined): string | null {
  if (!gap || gap < 1) return null;
  return `S&P 500 not known for ${gap === 1 ? "1 day" : `${gap} days`} (counted as unchanged)`;
}

/** "Ahead of the S&P 500 by $1,234", or "... the S&P 500 at last close by ..." when a live pot is measured against
 *  SPY's last close (spyAt "close"): it never reads as live when only one side is. With `gap` (W6-6), the sessions
 *  whose SPY return is missing are named after it. */
export function vsSpyText(vs: number, spyAt: SpyAt, amount = true, gap?: number): string {
  const g = spyGapText(gap), level = isLevel(vs);
  return `${level ? "Level with" : vs >= 0 ? "Ahead of" : "Behind"} the S&P 500${spyAt === "close" ? " at last close" : ""}${amount && !level ? ` by ${money(Math.abs(vs))}` : ""}${g ? ` · ${g}` : ""}`;
}

/** The gap is level: under a dollar. One rule for Home and Results (R3-APP-4), and for both lines of Home (R4-APP-8). */
export const isLevel = (gap: number) => Math.abs(gap) < 1;
/** "Ahead of the same amount in SPY by $1,234" (#719): the pot against SPY held at the pot's own invested share each
 *  day. "at last close" under the same rule as vsSpyText, so the two lines never disagree about what is live. */
export function vsSameText(vs: number, spyAt: SpyAt, amount = true, gap?: number): string {
  const g = spyGapText(gap), level = isLevel(vs);
  return `${level ? "Level with" : vs >= 0 ? "Ahead of" : "Behind"} the same amount in SPY${spyAt === "close" ? " at last close" : ""}${amount && !level ? ` by ${money(Math.abs(vs))}` : ""}${g ? ` · ${g}` : ""}`;
}

/** What the "same amount in SPY" line means, for its title and the Details row. */
export const SAME_AMOUNT_NOTE = "SPY held at the pot's own invested share each day, the rest in cash: the same amount in the market, without the stock picking";

/** The book marked at the account's prices, or null when they may not be used (see the top of this file).
 *  The engine's minute ledger is not read here on purpose: what the account holds is compared with the book itself, so
 *  a day position that filled shows as a stock or a count the book does not have, and this keeps working whatever the
 *  minute row carries (issue #384 will add the multi-day holdings to it). */
export function liveBook(book: Book | null | undefined, marks: Marks | null | undefined, o: Pick<Overview, "today"> | undefined,
  now = Date.now()): LiveBook | null {
  const close = book?.session ? book.equityReported ?? book.equity : null;
  if (!book?.session || close === null || !marks || !book.positions.length || book.now) return null; // R5-APP-1: traded since
  // stale; today's close already booked; or a trade today moved cash the close does not know (the same shares at the
  // end of a round trip would hide it)
  if (!(now - marks.at <= STALE_MS) || book.session >= etDay(now) || Number(o?.today?.trades ?? 0) > 0) return null;
  const held = new Map<string, number>();
  for (const p of book.positions) held.set(p.symbol, (held.get(p.symbol) ?? 0) + p.qty);
  if (held.size !== Object.keys(marks.by).length) return null;
  for (const [s, qty] of held) {
    const m = marks.by[s];
    if (!m || !fin(m.price) || m.price <= 0 || !(Math.abs(m.qty - qty) < 1e-6)) return null;
  }
  // R7-APP-4: on the morning of a split the prices are in the new shares and the book still in the old ones
  if (book.positions.some((p) => p.mark > 0 && splitLike(marks.by[p.symbol].price, p.mark))) return null;
  // W6-5 (#1579): each stock by its own last trade. No trade yet today (a halt, or IEX has not printed it since the
  // open): its price is the book's close mark, it adds nothing to today and its row has no change today (its last
  // trade's previous close would be the day before: yesterday's move read as today's). A trade today older than
  // QUIET_MS: its price stands, and its row says the trade's time.
  const today = etDay(now);
  // W6-8 (#1598): a row's "today" starts from the book's close mark, as the pot's does, so the rows add up
  // R49-WEB-2: after days without a booked close (the engine was off) that close is not yesterday's: then the price service's own
  const gap = sinceLabel(book.session, today) !== "today";
  const by: Marks["by"] = {};
  for (const [sym, m] of Object.entries(marks.by)) {
    const mark = book.positions.find((p) => p.symbol === sym && p.mark > 0)?.mark;
    const at = m.at !== undefined && Number.isFinite(m.at) ? m.at : null;
    if (at !== null && etDay(at) < today && mark !== undefined) by[sym] = { ...m, price: mark, prevClose: null, closeOnly: true };
    else if (at !== null && now - at > QUIET_MS) by[sym] = { ...m, prevClose: gap ? m.prevClose : mark ?? m.prevClose, quietAt: at };
    else by[sym] = { ...m, prevClose: gap ? m.prevClose : mark ?? m.prevClose };
  }
  const dayPnl = book.positions.reduce((a, p) => a + p.qty * (by[p.symbol].price - p.mark), 0);
  return { ...marks, by, pot: close + dayPnl, dayPnl, dayPct: close ? (dayPnl / close) * 100 : 0 };
}

// ---------------------------------------------------------------- the engine's minute row (#384)
// Contract (issue #384, docs/ops/ledger.md "The minute row"): kb_overview `ledger.multi_day` = { v: 1, cash_ledger,
// invested, settling: [symbol], positions: [{ rule, symbol, qty, avg_cost, mark, mark_ts, mark_from, value }] }.
// - Authoritative: the pot is the row's equity (potNow: min(equity_venue, equity_shadow)); the holdings' shares are
//   the booked book (kb_book); the row's marks are the prices that equity counts each holding at.
// - Day positions come ONLY from `ledger.positions`. `multi_day.positions` is never added to them: the same stock would
//   show twice (as a day position and as a book row). It only prices the book's own rows.
// - Used only as the fallback for the rows' prices when the account's live prices may not be (liveBook null), and only
//   when the row is today's, the book is the last close's, nothing is settling (orders filling, 15:50-15:57 ET) and
//   the row lists exactly the book's holdings with the same shares. Anything else: the close marks, as before.

/** A book priced from one source, as markOf reads it. */
export interface PricedBook { by: Record<string, Mark>; pot: number }
export interface EngineBook extends PricedBook { at: number }

export { parseMinuteBook };

/** The book priced at the engine's minute marks, or null when they may not be used (see above). `prevClose` is the
 *  book's close mark, so a row's "today" is against the last close, as the pot's is. */
export function engineMarks(book: Book | null | undefined, o: Pick<Overview, "ledger"> | undefined, now = Date.now()): EngineBook | null {
  const l = o?.ledger;
  if (!book?.session || !book.positions.length || !l) return null;
  const at = Date.parse(l.ts), today = etDay(now);
  // R5-APP-1: a book that heldBook made of this very row (`now`) is priced by it too, whatever else the row lists
  const old = etDay(at) !== today, gap = sinceLabel(book.session, today) !== "today"; // R49-WEB-2: that close is not yesterday's
  if (!Number.isFinite(at) || (!book.now && (old || book.session >= today))) return null;
  const m = parseMinuteBook(l.multi_day);
  if (!m || (!book.now && (m.settling.length || m.positions.length !== book.positions.length))) return null;
  const row = new Map(m.positions.map((p) => [`${p.rule}|${p.symbol}`, p]));
  if (row.size !== m.positions.length) return null;
  const by: Record<string, Mark> = {};
  for (const p of book.positions) {
    const x = row.get(`${p.rule}|${p.symbol}`);
    if (!x || !(Math.abs(x.qty - p.qty) < 1e-6)) return null;
    const q = (by[p.symbol]?.qty ?? 0) + p.qty;
    if (by[p.symbol] && by[p.symbol].price !== x.mark) return null; // one stock, one price
    by[p.symbol] = { qty: q, price: x.mark, prevClose: p.mark > 0 && !old && !gap ? p.mark : null, ...(old ? { quietAt: at } : {}) };
  }
  return { at, by, pot: Math.min(l.equity_venue, l.equity_shadow) };
}

/** W-4 (third audit): the share of the pot on screen that is in stocks, the rest being cash, from what the page has
 *  already loaded. It follows the pot's own source (`p`: potLive's answer), so the two never disagree:
 *  - the book priced live or at the engine's minute marks (the account holds exactly the book): the holdings at those
 *    prices over that pot;
 *  - the engine's minute row with other holdings than the book's (a fill since the close: heldBook's `now`): the row's own
 *    `multi_day.invested` plus its day positions over the row's equity;
 *  - a booked close: kb_book's invested over its equity.
 *  `at: "close"` with a pot that is not that close (none of the above could be read): the caller says "at the last
 *  close". Null when nothing says. */
export function investedShare(book: Book | null | undefined, p: { pot: number; live: PricedBook | null; engine: PricedBook | null; fresh: Fresh | null } | null | undefined,
  o?: Pick<Overview, "ledger">): { share: number; at: "now" | "close" } | null {
  const share = (invested: number, pot: number) => (fin(invested) && invested >= 0 && pot > 0 ? Math.min(1, invested / pot) : null);
  const priced = book?.now ? null : p?.live ?? p?.engine;
  if (book && priced) {
    const x = share(book.positions.reduce((a, q) => a + q.qty * (priced.by[q.symbol]?.price ?? NaN), 0), priced.pot);
    if (x !== null) return { share: x, at: "now" };
  }
  const l = o?.ledger;
  if (p?.fresh?.kind === "engine" && l) {
    const m = parseMinuteBook(l.multi_day);
    const day = Object.values(l.positions ?? {}).reduce((a, q) => a + q.qty * (q.last ?? q.fill ?? 0), 0);
    const x = m && (book?.now || !m.settling.length) ? share(m.invested + day, p.pot) : null;
    if (x !== null) return { share: x, at: "now" };
  }
  const closeEq = book?.session ? book.equityReported ?? book.equity : null; // the close the pot shows (potNow)
  const x = book && closeEq !== null && book.invested !== null ? share(book.invested, closeEq) : null;
  return x !== null ? { share: x, at: "close" } : null;
}

/** One stock's live price for lib/book.holdingView; null when the page is not live. */
export function markOf(live: PricedBook | null | undefined, symbol: string): LiveMark | null {
  const m = live?.by[symbol];
  return live && m ? { price: m.price, prevClose: m.prevClose, pot: live.pot,
    ...(m.quietAt !== undefined ? { asOf: m.quietAt } : {}), ...(m.closeOnly ? { closeOnly: true } : {}) } : null;
}

/** The pot for Home and Positions: live when the marks may be used, else exactly potNow. `fresh` says which. */
/** `engine` (#384): when the pot is the engine's minute row, the book's rows priced at that same row's marks, else null.
 *  The rows' figures and the pot then come from one source, as with `live`. */
export function potLive(run: Pick<Run, "amount_usd">, o: Pick<Overview, "daily" | "ledger" | "today"> | undefined, book?: Book | null,
  series?: SeriesPoint[] | null, marks?: Marks | null, now = new Date()): PotNow & { live: LiveBook | null; engine: EngineBook | null; fresh: Fresh | null } {
  book = heldBook(book, o?.ledger); // R5-APP-1: before the live prices, whose list is the last close's too
  const live = liveBook(book, marks, o, now.getTime());
  if (live) return { pot: live.pot, dayPnl: live.dayPnl, dayPct: live.dayPct, dayLabel: sinceLabel(book!.session!, etDay(now)), today: true, positions: {}, source: "book", from: null,
    live, engine: null, fresh: { kind: "live", at: live.streamAt ?? live.at } };
  const p = potNow(run, o, book, series, now), f = p.from;
  const engine = f?.kind === "engine" && p.source === "book" ? engineMarks(book, o, now.getTime()) : null;
  return { ...p, live: null, engine: engine && engine.pot === p.pot ? engine : null,
    fresh: !f ? null : f.kind === "engine" ? { kind: "engine", at: Date.parse(f.ts) } : f };
}

