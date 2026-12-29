// #1321 (UI-03, audit 5): the Results page, built on the week (docs/design/results_page.md). Pure: unit-tested in
// results.test.ts.
//
// Data, all from answers that exist today (until kb_results, #1349, is applied):
// - kb_equity_series (lib/book.parseSeries): one close per session; with lib/book.mtmCurve the same amount in SPY.
// - kb_overview.daily[].spy_ret: SPY's return per session.
// - kb_results_orders (migration 0100, #1639): the run's orders, one row per order. While it is not in the database, the
//   same rows are made here from the kb_tape fills (paged with p_before, grouped by client order id).
// - kb_book_closed (lib/multiday.parseSold): the result of each sale.
// - kb_book at the period's start and at the latest close: what each stock added in the period.
// Nothing here invents a figure: a value the sources do not give is null and the page prints "—" or says why.
import type { Daily, TapeItem } from "./api";
import type { Book, SeriesPoint } from "./book";
import { mtmCurve } from "./book";
import { moneySign, signedMoney } from "./fmt";
import { isLevel } from "./marks";
import { addDays, isTradingDay } from "./nyse";
import { NAME } from "../brand/brand";
import { type Sold, saleResult } from "./multiday";

// ---------------------------------------------------------------- the line, with its peak

export interface Point {
  session: string;
  pot: number;
  /** SPY fully invested, from the same start */ spy: number;
  /** the same amount in SPY (SPY held at the pot's own invested share), null when the series carries no exposure */
  same: number | null;
  /** the highest close so far (the run's start amount counts) */ peak: number;
  /** how far the close is under that peak, in per cent (0 at a new high) */ belowPct: number;
  /** W6-6 (#1580): sessions up to this one with no SPY return (counted as 0%) */ spyGap: number;
  /** W6-6: this session's SPY return is missing */ spyMissing?: boolean;
}

/** W6-6 (#1580): how many sessions of `pts` (after `prev`) had no SPY return. */
export const spyGapIn = (pts: Point[], prev: Point | null) => (pts.at(-1)?.spyGap ?? 0) - (prev?.spyGap ?? 0);

export function points(start: number, series: SeriesPoint[], daily: Pick<Daily, "session" | "spy_ret">[]): Point[] {
  let peak = start;
  return mtmCurve(start, series, daily).map((c) => {
    peak = Math.max(peak, c.pot);
    return { session: c.session, pot: c.pot, spy: c.spy, same: c.spyMatched ?? null, peak,
      belowPct: peak > 0 ? Math.max(0, ((peak - c.pot) / peak) * 100) : 0, spyGap: c.spyGap ?? 0, ...(c.spyMissing ? { spyMissing: true } : {}) };
  });
}

// ---------------------------------------------------------------- dates

const DAY_MS = 86_400_000;
const utc = (s: string) => new Date(s + "T00:00:00Z");
const iso = (d: Date) => d.toISOString().slice(0, 10);
/** The Monday of a session's week (Mon–Fri weeks). */
export function mondayOf(session: string): string {
  const d = utc(session);
  return iso(new Date(d.getTime() - ((d.getUTCDay() + 6) % 7) * DAY_MS));
}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
/** "7 Dec" */
export const dm = (s: string) => { const d = utc(s); return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`; };
/** "Mon 7 Dec" */
export const wdm = (s: string) => `${WD[utc(s).getUTCDay()]} ${dm(s)}`;
/** "7–11 Dec", "30 Nov–4 Dec", "7 Dec" */
export function span(from: string, to: string): string {
  if (from === to) return dm(from);
  const a = utc(from), b = utc(to);
  return a.getUTCMonth() === b.getUTCMonth() ? `${a.getUTCDate()}–${dm(to)}` : `${dm(from)}–${dm(to)}`;
}
/** "7 to 11 December" for a screen reader */
function spanSaid(from: string, to: string): string {
  const a = utc(from), b = utc(to);
  const long = (d: Date) => `${d.getUTCDate()} ${MONTHS_LONG[d.getUTCMonth()]}`;
  if (from === to) return long(a);
  return a.getUTCMonth() === b.getUTCMonth() ? `${a.getUTCDate()} to ${long(b)}` : `${long(a)} to ${long(b)}`;
}
/** A fill's session: the New York date of the broker's fill time (or the row's time). */
const etDay = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" });
export const sessionOf = (ts: string) => etDay.format(new Date(ts));

// ---------------------------------------------------------------- figures for a stretch of sessions

export interface Figures {
  from: string; to: string; sessions: number;
  potPct: number; potUsd: number;
  spyPct: number;
  samePct: number | null; sameUsd: number | null;
  /** the deepest below-peak value inside the stretch, and at its last close */ maxBelow: number; belowNow: number;
}

/** The change over `pts` (consecutive sessions), measured from the close before the first of them (`prev`), or from the
 *  run's start amount when there is none. */
export function figures(pts: Point[], prev: Point | null, start: number): Figures | null {
  if (!pts.length) return null;
  const last = pts[pts.length - 1];
  const base = prev ?? { pot: start, spy: start, same: start };
  const potPct = base.pot > 0 ? (last.pot / base.pot - 1) * 100 : 0;
  const spyPct = base.spy > 0 ? (last.spy / base.spy - 1) * 100 : 0;
  const samePct = last.same !== null && base.same !== null && base.same > 0 ? (last.same / base.same - 1) * 100 : null;
  return {
    from: pts[0].session, to: last.session, sessions: pts.length,
    potPct, potUsd: last.pot - base.pot, spyPct,
    samePct, sameUsd: samePct === null ? null : (base.pot * samePct) / 100,
    maxBelow: Math.max(...pts.map((p) => p.belowPct)), belowNow: last.belowPct,
  };
}

// ---------------------------------------------------------------- periods

export type PeriodKey = "week" | "month" | "run";
export interface Period { key: PeriodKey; pts: Point[]; prev: Point | null; label: string; enabled: boolean;
  /** the switch's word: "This week", or "Last week" while today's week has no close yet (W6-30) */ name?: string }

/** W6-30 (#1599): the week's last trading day (lib/nyse: a Thursday before Christmas or Good Friday). */
export function weekEnd(session: string): string {
  const fri = addDays(mondayOf(session), 4);
  for (let d = fri, i = 0; i < 5; d = addDays(d, -1), i++) if (isTradingDay(d)) return d;
  return fri;
}
/** Today in New York (YYYY-MM-DD). */
export const nyToday = (now = new Date()) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(now);

/** The three periods, each ending at the latest close. `runStart`: the run's first day (kb_runs started_on). */
/** `over`: the run ended, or is a replay: nothing is added to it any more, so nothing is "so far". */
export function periods(all: Point[], runStart: string | null, today = nyToday(), over = false): Period[] {
  if (!all.length) return [];
  const last = all[all.length - 1].session;
  const cut = (from: string) => {
    const i = all.findIndex((p) => p.session >= from);
    return { pts: i < 0 ? [] : all.slice(i), prev: i > 0 ? all[i - 1] : null };
  };
  const mon = mondayOf(last);
  const week = cut(mon);
  const month = cut(last.slice(0, 7) + "-01");
  // W6-30: a week is done at its last trading day (not only on a Friday); it is "Last week" once today is in a later week
  const name = mondayOf(today) > mon ? "Last week" : "This week";
  const weekLabel = last >= weekEnd(last) ? `${name} · ${wdm(week.pts[0]?.session ?? mon)}–${wdm(last)}` : `${name} · ${span(week.pts[0]?.session ?? mon, last)}${over ? "" : " · so far"}`;
  const m = utc(last);
  const monthLabel = `${MONTHS_LONG[m.getUTCMonth()]} · ${month.pts.length} session${month.pts.length === 1 ? "" : "s"}${over || today.slice(0, 7) > last.slice(0, 7) ? "" : " so far"}`;
  const first = runStart ?? all[0].session;
  const early = all.length < 5;
  return [
    { key: "week", ...week, label: weekLabel, enabled: true, name },
    { key: "month", ...month, label: monthLabel, enabled: !early },
    { key: "run", pts: all, prev: null, label: `Since ${dm(first)} · ${all.length} session${all.length === 1 ? "" : "s"}`, enabled: !early },
  ];
}

/** Owner's choice 1A (results_page.md): since the start in the run's first eight weeks, then this month; in the first
 *  week (fewer than five sessions) this week, the only period enabled. */
export function defaultPeriod(all: Point[], runStart: string | null): PeriodKey {
  if (all.length < 5) return "week";
  const first = runStart ?? all[0].session;
  const days = (utc(all[all.length - 1].session).getTime() - utc(first).getTime()) / DAY_MS;
  return days < 56 ? "run" : "month";
}

export const PERIOD_TEXT: Record<PeriodKey, (runStart: string) => string> = {
  week: () => "This week", month: () => "Month", run: (s) => `Since ${dm(s)}`,
};

// ---------------------------------------------------------------- orders (one per order, not per fill)

type Fill = Extract<TapeItem, { kind: "fill" }>;
export interface Order {
  key: string; session: string; side: "buy" | "sell"; symbol: string; qty: number; avgPx: number;
  /** the sale's result: the fills' own, else kb_book_closed's for that sale; null when neither says */ pnl: number | null;
  reason: string | null; stop: boolean;
}
const STOP_REASONS = new Set(["stop", "failsafe_stop"]);

/** One order as kb_results_orders gives it (migration 0100), before the closed book fills what the fills do not say. */
export interface OrderRow {
  key: string; session: string; side: "buy" | "sell"; symbol: string; qty: number; avg_px: number; pnl_usd: number | null; reason: string | null;
}

/** The orders of the run's fills: what kb_results_orders does in the database (keep both the same). */
export function groupFills(tape: TapeItem[]): OrderRow[] {
  const by = new Map<string, { fills: Fill[]; session: string }>();
  for (const t of tape) {
    if (t.kind !== "fill" || !(t.qty > 0) || !Number.isFinite(t.venue_px)) continue;
    const session = sessionOf(t.filled_at ?? t.ts);
    const key = t.coid ? `c:${t.coid}` : `${session}|${t.symbol}|${t.side}`;
    const g = by.get(key) ?? { fills: [], session };
    g.fills.push(t);
    by.set(key, g);
  }
  const out: OrderRow[] = [];
  for (const [key, { fills, session }] of by) {
    const f0 = fills[0];
    const qty = fills.reduce((a, f) => a + f.qty, 0);
    const avgPx = fills.reduce((a, f) => a + f.qty * f.venue_px, 0) / qty;
    const reason = fills.find((f) => f.exit_reason)?.exit_reason ?? null;
    let pnl: number | null = null;
    if (f0.side === "sell") {
      const own = fills.filter((f) => f.pnl_usd !== null && f.pnl_usd !== undefined);
      if (own.length === fills.length) pnl = own.reduce((a, f) => a + (f.pnl_usd as number), 0);
    }
    out.push({ key, session, side: f0.side, symbol: f0.symbol, qty, avg_px: avgPx, pnl_usd: pnl, reason });
  }
  return out;
}

/** The page's orders, oldest first, sales before buys: a sale without its own result or reason takes the closed book's. */
export function ordersOf(rows: OrderRow[], sold: Sold[] = []): Order[] {
  return rows.map((r): Order => {
    const coid = r.key.startsWith("c:") ? r.key.slice(2) : null;
    const closed = r.side === "sell" ? sold.find((s) => s.symbol === r.symbol && s.closed === r.session) : undefined;
    return { key: r.key, session: r.session, side: r.side, symbol: r.symbol, qty: r.qty, avgPx: r.avg_px,
      pnl: r.pnl_usd ?? (r.side === "sell" ? saleResult(sold, { symbol: r.symbol, session: r.session, coid }) : null),
      reason: r.reason ?? closed?.reason ?? null, stop: STOP_REASONS.has(r.reason ?? "") };
  }).sort((a, b) => a.session.localeCompare(b.session) || (a.side === b.side ? a.symbol.localeCompare(b.symbol) || a.key.localeCompare(b.key) : a.side === "sell" ? -1 : 1));
}

/** #1639: the run's orders in one call. No list (null: the function is not in the database yet): the tape is paged as before.
 *  Any other failure stays an error. `complete` is false only when the paging stopped at its cap. */
export async function runOrders(rpc: () => Promise<unknown>, tape: (before?: string) => Promise<TapeItem[]>, from: string):
  Promise<{ rows: OrderRow[]; complete: boolean }> {
  const got = await rpc();
  if (Array.isArray(got)) return { rows: got as OrderRow[], complete: true };
  const t = await tapeSince(tape, from);
  return { rows: groupFills(t.items), complete: t.complete };
}

// ---------------------------------------------------------------- weeks

export const arrowMoney = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : `${["▼ ", "", "▲ "][moneySign(v) + 1]}${signedMoney(v)}`;
export const arrowPct = (v: number | null | undefined, dp = 1) => {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  const r = Number(v.toFixed(dp));
  return `${r > 0 ? "▲ +" : r < 0 ? "▼ −" : ""}${Math.abs(r).toFixed(dp)}%`;
};

/** "Sold BIIB ▲ +$446.69, PFE ▼ −$17.40." · "Bought 21 stocks." · "Sold 2, bought 3." · "No orders this week." ·
 *  "Stop-out: TSLA ▼ −$205.00." (content table of results_page.md section 4) */
export function weekSentence(orders: Order[]): string {
  if (!orders.length) return "No orders this week.";
  const sells = orders.filter((o) => o.side === "sell"), buys = orders.filter((o) => o.side === "buy");
  const of = (list: Order[]) => [...new Set(list.map((o) => o.symbol))], names = of(orders).length;  // two orders of a stock are one stock
  const n = (k: number) => `${k} stock${k === 1 ? "" : "s"}`;
  if (names > 3) {
    if (!sells.length) return `Bought ${n(of(buys).length)}.`;
    if (!buys.length) return `Sold ${n(of(sells).length)}.`;
    return `Sold ${of(sells).length}, bought ${of(buys).length}.`;
  }
  const item = (o: Order) => (o.pnl === null ? o.symbol : `${o.symbol} ${arrowMoney(o.pnl)}`);
  const parts: string[] = [];
  const plain = sells.filter((o) => !o.stop), stops = sells.filter((o) => o.stop);
  if (plain.length) parts.push(`Sold ${plain.map(item).join(", ")}.`);
  if (stops.length) parts.push(`Stop-out: ${stops.map(item).join(", ")}.`);
  if (buys.length) parts.push(`Bought ${of(buys).join(", ")}.`);
  return parts.join(" ");
}

export interface Week {
  monday: string; fig: Figures; days: Point[]; prev: Point | null; orders: Order[];
  sold: number; bought: number; sentence: string; soFar: boolean;
  /** the row's name for a screen reader (results_page.md section 7) */ said: string;
}

const said = (v: number) => `${v >= 0 ? "up" : "down"} ${Math.abs(Number(v.toFixed(1)))} per cent`;

/** One row per Mon–Fri week with a close, newest first. `soFar`: the latest week before its Friday, while the run is not `over`. `orders` null: not read (yet, or it
 *  `failed`), and a week says so instead of "no orders"; so do the weeks before `since`, the oldest order read when not all were. */
export function weeks(all: Point[], start: number, orders: Order[] | null, failed = false, since = "", over = false): Week[] {
  const groups = new Map<string, Point[]>();
  for (const p of all) groups.set(mondayOf(p.session), [...(groups.get(mondayOf(p.session)) ?? []), p]);
  const out: Week[] = [], last = all.at(-1)?.session ?? "";
  for (const [monday, days] of groups) {
    const missing = !!orders && !!since && monday < mondayOf(since), notRead = failed || missing;
    const unread = orders && !missing ? null : notRead ? "Orders not loaded" : "Orders loading";
    const i = all.indexOf(days[0]);
    const prev = i > 0 ? all[i - 1] : null;
    const fig = figures(days, prev, start)!;
    const os = (orders ?? []).filter((o) => mondayOf(o.session) === monday && o.session <= last); // W9-6: the row and the fact "Orders" count to the same close
    const sold = os.filter((o) => o.side === "sell").length, bought = os.filter((o) => o.side === "buy").length;
    const soFar = !over && monday === mondayOf(all[all.length - 1].session) && fig.to < weekEnd(fig.to); // W6-30: a short week ends early
    const sellNames = [...new Set(os.filter((o) => o.side === "sell").map((o) => o.symbol))];
    const orderSaid = unread ? unread.toLowerCase() : !os.length ? "no orders" : [sold ? `sold ${sellNames.length <= 3 ? sellNames.join(" and ") : `${sold} stocks`}` : "",
      bought ? `bought ${bought} stock${bought === 1 ? "" : "s"}` : ""].filter(Boolean).join(", ");
    out.push({ monday, fig, days, prev, orders: os, sold, bought, sentence: unread ? `${unread}${notRead ? "." : "…"}` : weekSentence(os), soFar,
      said: `Week of ${spanSaid(fig.from, fig.to)}${soFar ? " so far" : ""}, pot ${said(fig.potPct)}, SPY ${said(fig.spyPct)}, ${orderSaid}` });
  }
  return out.reverse();
}

// ---------------------------------------------------------------- what helped, what hurt

export interface Contribution { symbol: string; usd: number; pct: number | null; state: "open" | "sold" }

/** What each stock added in the period, in dollars: its value at the latest close, less its value at the close before
 *  the period (`startBook`; null for the run's start: nothing held), less what was bought, plus what was sold, plus the
 *  dividends booked in the period, also of the holdings `sold` in it. A spin-off in the period moves its part of the parent's
 *  cost to the new stock (R29-APP-2). Per cent of what was at work in it (start value, buys, and cost moved). */
export function contributions(startBook: Pick<Book, "positions" | "spinOffs"> | null, endBook: Pick<Book, "positions" | "session" | "spinOffs">, orders: Order[], sold: Pick<Sold, "symbol" | "closed" | "dividends">[] = []): Contribution[] {
  const rows = new Map<string, { start: number; end: number; buys: number; sells: number; div: number; moved: number; open: boolean }>();
  const row = (s: string) => {
    const r = rows.get(s) ?? { start: 0, end: 0, buys: 0, sells: 0, div: 0, moved: 0, open: false };
    rows.set(s, r);
    return r;
  };
  const startDiv = new Map<string, number>();
  for (const p of startBook?.positions ?? []) { row(p.symbol).start += p.qty * p.mark; startDiv.set(p.symbol, (startDiv.get(p.symbol) ?? 0) + p.dividends); }
  for (const p of endBook.positions) { const r = row(p.symbol); r.end += p.qty * p.mark; r.open = true; r.div += p.dividends; }
  const until = endBook.session;
  for (const x of sold) if (!until || x.closed <= until) row(x.symbol).div += x.dividends ?? 0;
  for (const [s, d] of startDiv) row(s).div -= d;
  for (const o of orders) {
    if (until && o.session > until) continue; // filled after the latest booked close: not in the book yet
    const r = row(o.symbol);
    if (o.side === "buy") r.buys += o.qty * o.avgPx; else r.sells += o.qty * o.avgPx;
  }
  // each book lists the spin-offs of the run up to its own close: the period's are what the later one has more
  for (const [b, k] of [[endBook, 1], [startBook, -1]] as const) for (const x of Array.isArray(b?.spinOffs) ? b.spinOffs : []) {
    const usd = Number(x?.usd) * k, from = rows.get(x?.parent), to = rows.get(x?.symbol);
    if (usd && from && to) { from.moved += usd; to.moved -= usd; }
  }
  return [...rows].map(([symbol, r]) => {
    const usd = r.end - r.start - r.buys + r.sells + Math.max(0, r.div) + r.moved;
    const atWork = r.start + r.buys - r.moved;
    return { symbol, usd: Math.round(usd * 100) / 100, pct: atWork > 0 ? (usd / atWork) * 100 : null, state: r.open ? "open" as const : "sold" as const };
  }).filter((c) => Math.abs(c.usd) >= 0.005 || c.state === "open");
}

/** The top and bottom three: gains only among the helped, losses only among the hurt. */
export function helpedHurt(cs: Contribution[], n = 3) {
  const sorted = [...cs].sort((a, b) => b.usd - a.usd);
  return { helped: sorted.filter((c) => c.usd > 0).slice(0, n), hurt: sorted.filter((c) => c.usd < 0).reverse().slice(0, n), all: sorted };
}

// ---------------------------------------------------------------- sentences

/** "$955 ahead of the same amount in SPY." / "$412 behind …" / under $1 "Level with …" */
export function comparison(potUsd: number, sameUsd: number | null): string | null {
  if (sameUsd === null) return null;
  const d = potUsd - sameUsd;
  if (isLevel(d)) return "Level with the same amount in SPY.";
  return `$${Math.round(Math.abs(d)).toLocaleString("en-US")} ${d > 0 ? "ahead of" : "behind"} the same amount in SPY.`;
}

export const SAME_NOTE = `The same amount in SPY: what the pot would show if the share ${NAME} had invested each day had been in SPY `
  + "instead. SPY is fully invested, so it moves more.";

/** Every fill of the run from `from` (YYYY-MM-DD) on, paging kb_tape back with p_before (500 rows a page, at most
 *  `maxPages`). `complete` is false when the cap stopped it before reaching `from`. */
export async function tapeSince(page: (before?: string) => Promise<TapeItem[]>, from: string, maxPages = 20):
  Promise<{ items: TapeItem[]; complete: boolean }> {
  const items: TapeItem[] = [];
  const seen = new Set<string>();
  let before: string | undefined;
  for (let i = 0; i < maxPages; i++) {
    const rows = await page(before);
    let fresh = 0;
    for (const r of rows) { const k = tapeKey(r); if (!seen.has(k)) { seen.add(k); items.push(r); fresh++; } }
    const oldest = rows[rows.length - 1]?.ts;
    if (rows.length < 500 || !oldest || sessionOf(oldest) < from) return { items, complete: true };
    const next = nextTapeBefore(oldest, before, fresh > 0);
    if (next === undefined) return { items, complete: true };
    before = next;
  }
  return { items, complete: false };
}

/** W6-9 (#1598): one tape row's identity (rows have no common id): its whole content. */
export const tapeKey = (it: TapeItem) => JSON.stringify(it);
/** The rows once each, in their order (pages that overlap at their boundary give some rows twice). */
export function dedupeTape(items: TapeItem[]): TapeItem[] {
  const seen = new Set<string>();
  return items.filter((it) => { const k = tapeKey(it); if (seen.has(k)) return false; seen.add(k); return true; });
}
/** W6-9 (#1598): the next page's `p_before`. kb_tape pages with a strict `ts < p_before`, so rows that share the last
 *  row's time and fell outside the page were never fetched. The next page therefore starts 1 ms after that time (the
 *  rows of that instant come again and are dropped as duplicates); when that brings nothing new, it steps past the
 *  instant (the strict cursor, as before). Undefined: no further page. */
export function nextTapeBefore(oldest: string, before: string | undefined, progressed = true): string | undefined {
  const t = Date.parse(oldest);
  const overlap = Number.isFinite(t) ? new Date(t + 1).toISOString() : oldest;
  const next = overlap !== before && progressed ? overlap : oldest;
  return next === before ? undefined : next;
}
