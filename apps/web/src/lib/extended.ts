// #1070 (owner, 7 Dec 2026): an extended-hours price on Home and Positions, outside the regular session.
// The pot is valued at the official 16:00 ET close (kb_book) and stays so: what this file makes is a separate,
// clearly labelled estimate ("Overnight · 03:12 ET: pot ≈ $95,840 (+0.3% vs last close)") that never replaces the
// booked value or the pot figure, never feeds a chart's booked line, and is never read by the engine (it lives only in
// the page). Sources: /api/extended (api/extended.ts), the held stocks' latest SIP trade.
// Shown only when:
//   - it is an extended window now (api/_extsession.ts extWindow) and not the regular session (lib/engineclock.ts
//     marketHours; on an NYSE holiday there is no pre-market or after-hours window);
//   - the book has a booked session and holdings;
//   - a held stock has a print after that session's regular close, itself outside a regular session.
// No such print yet: "No extended-hours trades yet". The estimate is
//   pot ≈ the booked close + the sum over the book's rows of shares x (extended price - the row's close mark)
// over the stocks that have a print; the others stay at their close. Pure: unit-tested in extended.test.ts.
import { type ExtSession, SESSION_LABEL, etHm, etParts, extWindow } from "../../api/_extsession";
import { type Book, splitLike } from "./book";
import { marketHours } from "./engineclock";
import { closeMin, isTradingDay } from "./nyse";
import { money, pct, px } from "./fmt";

export { SESSION_LABEL, type ExtSession };

/** How often the page asks /api/extended (the function itself reads Alpaca at most once a minute). */
export const EXT_POLL_MS = 60_000;
/** An answer older than this is not shown any more (the function keeps its last good read for 3 minutes). */
export const EXT_STALE_MS = 5 * 60_000;

export interface ExtPrint { price: number; at: number }
export interface ExtAnswer { at: number; window: ExtSession | null; delayed: boolean; by: Record<string, ExtPrint> }

const fin = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** /api/extended's answer -> ExtAnswer, or null when it is unavailable or not what the function sends. */
export function parseExtended(raw: unknown, received = Date.now()): ExtAnswer | null {
  const r = raw as { available?: unknown; as_of?: unknown; window?: unknown; feed?: unknown; prints?: unknown } | null;
  if (!r || r.available !== true || !Array.isArray(r.prints)) return null;
  const window = r.window === "pre" || r.window === "after" || r.window === "overnight" ? r.window : null;
  const asOf = typeof r.as_of === "string" ? Date.parse(r.as_of) : NaN;
  const by: Record<string, ExtPrint> = {};
  for (const p of r.prints as ({ symbol?: unknown; price?: unknown; at?: unknown } | null)[]) {
    const at = typeof p?.at === "string" ? Date.parse(p.at) : NaN;
    if (!p || typeof p.symbol !== "string" || !fin(p.price) || p.price <= 0 || !Number.isFinite(at)) return null;
    by[p.symbol] = { price: p.price, at };
  }
  return { at: Number.isFinite(asOf) ? asOf : received, window, delayed: r.feed === "delayed_sip", by };
}

/** The extended window now, or null: the regular session (holidays and early closes from lib/nyse.ts), the weekend,
 *  or the daytime of a holiday. */
export function extNow(now: number): ExtSession | null {
  if (marketHours(new Date(now))) return null;
  const { date } = etParts(now);
  const w = extWindow(now, closeMin(date));
  return w !== "overnight" && !isTradingDay(date) ? null : w;
}

/** The regular close of the ET session `day` (YYYY-MM-DD), in ms. */
export function closeAt(day: string): number {
  const close = closeMin(day);
  const guess = Date.parse(`${day}T00:00:00Z`) + (close + 300) * 60_000; // as if EST (UTC-5)
  return guess - (etParts(guess).min - close) * 60_000; // EDT: an hour less
}

/** The extended session a print at `at` traded in, or null when it is a regular-session print. */
export function printSession(at: number): ExtSession | null {
  const { date } = etParts(at);
  if (isTradingDay(date) && marketHours(new Date(at))) return null;
  return extWindow(at, closeMin(date));
}

export interface ExtRow { price: number; at: number; session: ExtSession; pct: number }
export type ExtView =
  | { state: "hidden"; /** the first answer is on its way */ waiting?: boolean }
  | { state: "none"; delayed: boolean; /** no answer, or an old one: the line keeps its place and says so */ off?: boolean }
  | { state: "ok"; pot: number; delta: number; pct: number; at: number; session: ExtSession; delayed: boolean; traded: number; held: number;
      by: Record<string, Omit<ExtRow, "pct">> };

/** What Home and Positions show (see the top of this file). `book` is only read. */
export function extendedView(book: Book | null | undefined, ans: ExtAnswer | null | undefined, now = Date.now()): ExtView {
  const HIDDEN = { state: "hidden" } as const;
  if (extNow(now) === null) return HIDDEN;
  const base = book?.session ? book.equityReported ?? book.equity : null;
  if (!book?.session || base === null || !book.positions.length || book.now) return HIDDEN; // R5-APP-1: traded since that close
  // the line's place was kept for the answer: it does not close again when there is none (owner, 24 Dec 2026: nothing jumps)
  if (!ans || ans.window === null || now - ans.at > EXT_STALE_MS) return { state: "none", delayed: false, off: true };
  const after = closeAt(book.session);
  const by: Record<string, Omit<ExtRow, "pct">> = {};
  for (const { symbol: sym, mark } of book.positions) {
    const x = ans.by[sym];
    if (x && mark > 0 && splitLike(x.price, mark)) continue; // R7-APP-4: before the open of its split it stays at its close
    const s = x && x.at > after && x.at <= now + 60_000 ? printSession(x.at) : null;
    if (x && s) by[sym] = { price: x.price, at: x.at, session: s };
  }
  const syms = Object.keys(by);
  if (!syms.length) return { state: "none", delayed: ans.delayed };
  const delta = book.positions.reduce((a, p) => a + (by[p.symbol] ? p.qty * (by[p.symbol].price - p.mark) : 0), 0);
  const newest = syms.map((s) => by[s]).sort((a, b) => b.at - a.at)[0];
  return { state: "ok", pot: base + delta, delta, pct: base ? (delta / base) * 100 : 0, at: newest.at, session: newest.session,
    delayed: ans.delayed, traded: syms.length, held: new Set(book.positions.map((p) => p.symbol)).size, by };
}

/** One holding's extended price against its own close mark, or null. */
export function extRow(v: ExtView, symbol: string, mark: number): ExtRow | null {
  const x = v.state === "ok" ? v.by[symbol] : undefined;
  return x ? { ...x, pct: mark > 0 ? ((x.price - mark) / mark) * 100 : 0 } : null;
}

/** "Overnight · 03:12 ET" */
export const sessionAt = (s: ExtSession, at: number) => `${SESSION_LABEL[s]} · ${etHm(at)} ET`;

/** Home's line: "Overnight · 03:12 ET: pot ≈ $95,840.12 (+0.30% vs last close)". */
export const potLineText = (v: Extract<ExtView, { state: "ok" }>) =>
  `${sessionAt(v.session, v.at)}: pot ≈ ${money(v.pot)} (${pct(v.pct)} vs last close)`;

/** A Positions row's line, short enough for one line on a phone (its place is kept while it is on its way): "After hours
 *  $161.20 (+0.36%)". The time stands once, in the pot's line above the list. */
export const rowLineText = (r: ExtRow) => `${SESSION_LABEL[r.session]} ${px(r.price)} (${pct(r.pct)})`;

export const THIN_NOTE = "Thin trading: few shares change hands outside the regular session, so these prices can jump. The pot stays at the last close.";
export const NONE_TEXT = "No extended-hours trades yet";
export const OFF_TEXT = "Extended-hours prices are not available right now";
/** The two lines of the estimate, the same on the web and the phones. */
export const extLines = (v: Exclude<ExtView, { state: "hidden" }>): [string, string] => [
  v.state === "none" ? (v.off ? OFF_TEXT : NONE_TEXT) : `${potLineText(v)} · ${v.traded} of ${v.held} stocks traded`,
  `Thin trading, estimate only${v.delayed ? " · 15 min delayed" : ""}. The pot stays at the last close.`];
/** As long as the longest answer, so the place kept while it is on its way breaks into as many lines. */
export const EXT_GHOST: [string, string] = extLines({ state: "ok", pot: 95_840.12, delta: 0, pct: 0.3, at: 0, session: "pre", delayed: true, traded: 20, held: 20, by: {} });
