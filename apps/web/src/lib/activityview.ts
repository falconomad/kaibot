// Activity as data: the rows of what kaibo did and passed on, their words and their sheets. Both apps draw exactly
// this (pages/Activity.tsx, the phone app's ActivityScreen); lib/useActivity.ts reads the answers. Pure.
import { NAME } from "../brand/brand";
import type { Halt, TapeItem } from "./api";
import type { CaEvent } from "./corpactions";
import { fmtR, haltText } from "./derive";
import { type Unfilled, unfilledDetail, unfilledLine, unfilledNext, unfilledText } from "./engineevents";
import { haltTone } from "./experiment";
import { causeText, exitText, explainSignal, ruleName } from "./explain";
import { clock, dateEt, day, money, px, shares, signedMoney, timeEt } from "./fmt";
import { STATE_TEXT, type Plan, reasonText } from "./multiday";
import { type Order, sessionOf, sharesText } from "./orders";
import { roomOutcome } from "./roomview";
import { FAILSAFE_STOP, type Fill, failsafeCoid, fillTime } from "./tapesales";

export const PAGE = 100;
// #1325 (UI-07): four filters; one is shown only when it can match something in the loaded part (All always is).
export type Filter = "all" | "orders" | "decisions" | "alerts";
export const FILTERS: [Filter, string][] = [["all", "All"], ["orders", "Orders"], ["decisions", "Decisions"], ["alerts", "Alerts"]];
/** ?show= of older links ("Since you last looked", bookmarks) to today's filters. */
const OLD_SHOW: Record<string, Filter> = { fills: "orders", skipped: "decisions", room: "decisions" };
export const showParam = (v: string | null): Filter => (v && (OLD_SHOW[v] ?? FILTERS.find(([k]) => k === v)?.[0])) || "all";
export type Signal = Extract<TapeItem, { kind: "signal" }>;
/** What the tape lists as a row of its own: a signal or a fill (0056's events become rows through their own kinds). */
export type Item = Exclude<TapeItem, { kind: "event" }>;
export type Row = { kind: "item"; it: Signal; ts: string } | { kind: "order"; o: Order; ts: string } | { kind: "plan"; p: Plan; ts: string }
  | { kind: "halt"; h: Halt; ts: string } | { kind: "ca"; c: CaEvent; ts: string } | { kind: "unf"; u: Unfilled; ts: string };
const tone = (v: number | null | undefined) => (!v ? "flat" : v > 0 ? "gain" : "loss");

const taken = (it: Signal) => it.mode === "live" && !!it.approved && !it.veto && (it.qty ?? 0) > 0;
function roomWhy(it: Signal) {
  const room = it.room ?? null;
  if (!room || taken(it)) return null;
  const blocked = room.status === "done" ? room.verdict === "veto" : ["timeout", "invalid", "error"].includes(room.status);
  const out = roomOutcome(room.status, room.verdict);
  return blocked && out ? `${out.label}${room.cause ? `: ${causeText(room.cause)}` : ""}` : null;
}

/** Why a sale sold: a multi-day fill (0050) carries the rule's sell code, an intraday fill the trade's exit reason.
 *  #884: a fill of a fail-safe stop (its client id) is that, whatever the decision said for the stock; a sale the
 *  watchdog made comes as `watchdog_close` (lib/tapesales.ts). */
function fillWhy(it: Fill) {
  if (it.source === "multi_day") return reasonText(failsafeCoid(it.coid) ? FAILSAFE_STOP : it.exit_reason);
  return it.exit_reason ? exitText(it.exit_reason) : "sold";
}
/** A tape item's time to show and sort by: a fill's broker time when it has one (#884), else the item's own. */
export const itemTs = (it: Item) => (it.kind === "fill" ? fillTime(it).ts : it.ts);

/** #1325: one order, whatever the number of fills: "Sold BIIB" · "9 shares at $301.11 average · a big daily move".
 *  The right side (approved prototype, 22 Dec 2026): a sale's result as a pill, a buy's amount plain. A sale whose result
 *  is not known yet shows its proceeds, plain; the proceeds of every sale are in its sheet. */
export function orderView(o: Order): View {
  const sold = o.side === "sell";
  const why = sold ? orderWhy(o) : null;
  const at = `${sharesText(o.qty)} at ${px(o.avgPx)}${o.fills.length > 1 ? " average" : ""}`;
  return { icon: sold ? "sold" : "bought", head: `${sold ? "Sold" : "Bought"} ${o.symbol}`,
    line: [at, why, o.fills.length > 1 ? `${o.fills.length} fills` : null].filter(Boolean).join(" · "),
    ...(o.pnl !== null ? { value: signedMoney(o.pnl), valueTone: tone(o.pnl), result: true } : { value: money(o.value), valueTone: "" }) };
}
/** What one row shows. `result`: `value` is a sale's gain or loss, said so to a screen reader. */
export interface View { icon: string; head: string; line: string; value: string; valueTone: string; result?: boolean }

/** S7-22 (#1657): the clock time most of a day's timed rows share ("21:59 (15:59 ET)": every order of the weekly rule
 *  fills at the close), said once in the day's header; a row keeps its own time only when it differs. Null when no
 *  time is shared by two rows. */
export function sharedTimes(rows: { ts: string; timed: boolean }[], zone?: string): Map<string, string> {
  const by = new Map<string, Map<string, number>>();
  for (const r of rows) {
    if (!r.timed) continue;
    const d = dateEt(r.ts), t = clock(r.ts, zone);
    const m = by.get(d) ?? new Map<string, number>();
    m.set(t, (m.get(t) ?? 0) + 1);
    by.set(d, m);
  }
  const out = new Map<string, string>();
  for (const [d, m] of by) {
    const [t, n] = [...m].sort((a, b) => b[1] - a[1])[0];
    if (n >= 2) out.set(d, t);
  }
  return out;
}
/** "at the close, 21:59 (15:59 ET)" for the last ten minutes of the session in New York, else "at 14:02 (08:02 ET)". */
export const atWords = (ts: string, t: string) => { const et = timeEt(ts); return et >= "15:50" && et <= "16:00" ? `at the close, ${t}` : `at ${t}`; };
function orderWhy(o: Order) {
  const f = o.fills.find((x) => x.exit_reason) ?? o.fills[0];
  return fillWhy(f);
}
/** #1325: the weekly decision as a row: what it sells and buys, and when the orders go out. */
export function planView(p: Plan): View {
  const sells = p.orders.filter((o) => o.action === "sell" || o.sharesTarget < o.sharesNow).map((o) => o.symbol);
  const buys = p.orders.filter((o) => o.action === "buy" || (o.action === "resize" && o.sharesTarget > o.sharesNow)).map((o) => o.symbol);
  const list = (xs: string[]) => (xs.length ? (xs.length > 6 ? `${xs.slice(0, 6).join(", ")} +${xs.length - 6}` : xs.join(", ")) : "none");
  return { icon: "took", head: `Decided: ${ruleName(p.rule)}`,
    line: `sell ${list(sells)} · buy ${list(buys)}${p.fillsAt ? ` · orders at the close of ${day(p.fillsAt)}` : ""}`, value: "", valueTone: "" };
}

/** What one row says: the word for what happened, the stock, one plain sentence, one number. */
export function rowView(it: Signal): View {
  const ex = explainSignal(it, { taken: taken(it), roomWhy: roomWhy(it) });
  const cf = it.counterfactual ?? (!taken(it) ? it.room?.counterfactual ?? null : null);
  const word = it.mode === "shadow" ? "Test" : taken(it) ? "Took" : "Skipped";
  return { icon: it.mode === "shadow" ? "test" : taken(it) ? "took" : "skipped", head: `${word} ${it.symbol}`,
    line: ex.outcome.replace(/^Not bought: /, "").replace(/\.$/, ""),
    value: cf?.pnl_usd !== undefined ? `${it.mode === "shadow" ? "" : "would have "}${signedMoney(cf.pnl_usd)}` : taken(it) ? shares(it.qty ?? 0) : "",
    valueTone: cf?.pnl_usd !== undefined ? tone(cf.pnl_usd) : "" };
}

export const ICON: Record<string, string> = {
  bought: "M12 19 V5 M6 11 L12 5 L18 11", sold: "M12 5 V19 M6 13 L12 19 L18 13", took: "M5 12 L10 17 L19 7",
  skipped: "M7 7 L17 17 M17 7 L7 17", test: "M9 3 H15 M10 3 V9 L5 19 H19 L14 9 V3", halt: "M9 6 V18 M15 6 V18",
};

/** #1333 e: whether a row is about the stock (a decision: when it buys or sells it). S7-22: a ticker that starts with
 *  what is typed ("NV" finds NVDA). */
export function rowHas(r: Row, sym: string) {
  const is = (s: string | null | undefined) => !!s && s.toUpperCase().startsWith(sym);
  switch (r.kind) {
    case "item": return is(r.it.symbol);
    case "order": return is(r.o.symbol);
    case "ca": return is(r.c.symbol);
    case "unf": return is(r.u.symbol);
    case "plan": return r.p.orders.some((o) => is(o.symbol)) || r.p.sellSoon.some(is);
    default: return false;
  }
}

/** A corporate-action event as a row: its words come from lib/corpactions. */
export function caView(c: CaEvent): View {
  return { icon: c.icon, head: c.head, line: `${c.line} · ${clock(c.ts)}`, value: "", valueTone: "" };
}

/** #333: not filled at the close. */
export function unfView(u: Unfilled): View {
  return { icon: "skipped", head: u.symbol, line: `${unfilledLine(u)} · ${clock(u.ts)}`, value: "", valueTone: "" };
}

const secEt = (iso: string) => new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(iso));
const secCet = (iso: string) => new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(iso));


/** The filter a row belongs under. */
export const kindOf = (r: Row): Filter => (r.kind === "order" || r.kind === "unf" ? "orders"
  : r.kind === "item" || r.kind === "plan" ? "decisions" : r.kind === "halt" ? "alerts"
  : r.kind === "ca" ? (r.c.type === "spin_off_adopted" ? "orders" : r.c.type === "multi_day_ca_skip" ? "decisions" : r.c.tone !== "note" ? "alerts" : "all") : "all");
/** The stock typed in the search, as a ticker; nothing usable is null. */
export const cleanSymbol = (v: string | null | undefined) => v?.trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, "").slice(0, 12) || null;
/** Orders, decisions and plans have a clock time of their own; a halt's or an event's is in its line. */
export const timedKind = (r: Row) => r.kind === "item" || r.kind === "order" || r.kind === "plan";
export const symbolOf = (r: Row) => (r.kind === "item" ? r.it.symbol : r.kind === "order" ? r.o.symbol : r.kind === "ca" ? r.c.symbol : r.kind === "unf" ? r.u.symbol : null);
export const viewOf = (r: Row): View => (r.kind === "halt"
  ? { icon: "halt", head: haltText(r.h), line: `${haltTone(r.h.kind) === "breach" ? "Limit or safety halt" : "Note"} · ${clock(r.ts)}`, value: "", valueTone: "" }
  : r.kind === "ca" ? caView(r.c) : r.kind === "unf" ? unfView(r.u) : r.kind === "order" ? orderView(r.o) : r.kind === "plan" ? planView(r.p) : rowView(r.it));

/** One row as the list draws it, with its day's heading when it starts a day. */
export interface Shown { r: Row; v: View; symbol: string | null; side: "buy" | "sell" | null;
  /** colour v6: a decision is blue, a halt or an alert amber (approved prototype); the words say which limit; null: a stock's own tint */ tone: "blue" | "amber" | "grey" | null;
  alert: boolean; line: string; day: { date: string; time: string | null; sum: string | null } | null; last: boolean }

/** The list, day by day. `sums`: each send day's summary, left out while one stock is searched (it counts every stock). */
export function shownRows(rows: Row[], sums: Map<string, string>, symbol: string | null): Shown[] {
  const shared = sharedTimes(rows.map((r) => ({ ts: r.ts, timed: timedKind(r) })));
  return rows.map((r, i) => {
    const d = dateEt(r.ts), dayTime = shared.get(d) ?? null, v = viewOf(r), sym = symbolOf(r);
    const first = !i || dateEt(rows[i - 1].ts) !== d;
    const own = timedKind(r) ? clock(r.ts) : null;
    return { r, v, symbol: sym, side: r.kind === "order" ? r.o.side : null,
      tone: sym ? null : r.kind === "plan" ? "blue" : r.kind === "halt" || (r.kind === "ca" && r.c.tone !== "note") ? "amber" : "grey",
      alert: (r.kind === "halt" && haltTone(r.h.kind) === "breach") || (r.kind === "ca" && r.c.tone === "alert"),
      line: `${v.line}${own !== null && own !== dayTime ? ` · ${own}` : ""}`,
      day: first ? { date: d, time: dayTime ? atWords(r.ts, dayTime) : null, sum: (!symbol && sums.get(sessionOf(r.ts))) || null } : null,
      last: !rows[i + 1] || dateEt(rows[i + 1].ts) !== d };
  });
}

/** What an empty list says. */
export const emptyText = (o: { replay: boolean; symbol: string | null; any: boolean }) => (o.replay ? "Replays don't record activity: only live paper runs do."
  : o.symbol && o.any ? `Nothing for ${o.symbol} in the loaded part. Load older entries, or show every stock.`
  : o.any ? "Nothing of this kind in the loaded part. Choose All, or load older entries."
  : `Nothing yet. ${NAME}'s buys and sells are listed here as the broker fills them.`);

export interface SheetRow { k: string; v: string; num?: boolean; tone?: string }
/** A row's sheet. `text` comes before the rows, `notes` after them. A halt's body is the app's own (HaltSheetBody). */
export interface RowSheet { title: string; /** the rule whose experiment label stands on top */ rule: string | null; text: { t: string; muted?: boolean }[]; rows: SheetRow[];
  /** fills or planned orders: [bold, plain, muted] */ list: { title: string | null; items: [string, string, string][] } | null;
  notes: { t: string; code?: boolean }[]; /** "The result of the holding is under Positions, Closed." */ closed: boolean; tradeId: number | null; roomSignal: number | null }
const blank = (title: string): RowSheet => ({ title, rule: null, text: [], rows: [], list: null, notes: [], closed: false, tradeId: null, roomSignal: null });
export const CLOSED_NOTE = ["The result of the holding is under ", "Positions", ", Closed."] as const;

const fillLine = (it: Fill) => { const t = fillTime(it); return t.broker ? `Filled at the broker ${dateEt(t.ts)} ${secEt(t.ts)} ET (${secCet(t.ts)} CET)`
  : `Booked by ${NAME} ${dateEt(t.ts)} ${clock(t.ts)}. The broker's own fill time was not sent with this row; it can be a minute earlier.`; };

export function sheetOf(r: Row): RowSheet {
  if (r.kind === "halt") return blank("Halt");
  if (r.kind === "ca") return { ...blank(caView(r.c).head), text: [{ t: r.c.detail }] };
  if (r.kind === "unf") { const u = r.u; return { ...blank(unfilledText(u)), text: [{ t: unfilledDetail(u) },
    { t: `${unfilledNext(u)} A near-close order that is not filled by 16:00 ET expires.`, muted: true }],
    notes: [{ t: `${ruleName(u.rule)}${u.session ? ` · close of ${day(u.session)}` : ""} · reported ${dateEt(u.ts)} ${clock(u.ts)}` }] }; }
  if (r.kind === "plan") {
    const p = r.p;
    return { ...blank(planView(p).head),
      text: [{ t: `${ruleName(p.rule)} decided${p.decidedAfter ? ` after the close of ${day(p.decidedAfter)}` : ""}${p.fillsAt ? `; its orders go out at the close of ${day(p.fillsAt)}` : ""}.` },
        ...(!p.orders.length && p.sellSoon.length ? [{ t: `To sell: ${p.sellSoon.join(", ")}.` }] : [])],
      notes: p.note ? [{ t: p.note }] : [],
      list: p.orders.length ? { title: null, items: p.orders.map((o) => [`${o.action === "buy" ? "Buy" : o.sharesTarget === 0 ? "Sell" : o.sharesTarget > o.sharesNow ? "Add to" : "Trim"} ${o.symbol}`,
        `${sharesText(Math.abs(o.sharesTarget - o.sharesNow))}${o.why ? ` · ${o.action === "sell" || o.sharesTarget < o.sharesNow ? reasonText(o.why) : o.why.replace(/_/g, " ")}` : ""}`, STATE_TEXT[o.state]]) } : null };
  }
  if (r.kind === "order") {
    const o = r.o, sold = o.side === "sell";
    if (o.fills.length === 1) return { ...fillSheet(o.fills[0]), title: orderView(o).head };
    return { ...blank(orderView(o).head), rule: o.strategy,
      rows: [{ k: sold ? "Sold" : "Bought", v: `${sharesText(o.qty)} at ${px(o.avgPx)} average`, num: true }, { k: sold ? "Proceeds" : "Cost", v: money(o.value), num: true }, { k: "Rule", v: ruleName(o.strategy) },
        ...(sold ? [{ k: "Why it sold", v: orderWhy(o) }] : []), ...(sold && o.pnl !== null ? [{ k: "Result", v: signedMoney(o.pnl), num: true, tone: tone(o.pnl) }] : [])],
      list: { title: `${o.fills.length} fills`, items: o.fills.map((f) => { const t = fillTime(f); return ["", `${sharesText(f.qty)} at ${px(f.venue_px)}`, `${dateEt(t.ts)} ${secEt(t.ts)} ET (${secCet(t.ts)} CET)${t.broker ? "" : `, booked by ${NAME}`}`]; }) },
      closed: o.source === "multi_day" && sold && o.pnl === null, tradeId: o.tradeId ?? null };
  }
  const it = r.it, ex = explainSignal(it, { taken: taken(it), roomWhy: roomWhy(it) });
  const cf = it.counterfactual ?? (!taken(it) ? it.room?.counterfactual ?? null : null);
  return { ...blank(rowView(it).head), rule: it.strategy, text: [{ t: ex.outcome }, { t: ex.saw, muted: true }],
    rows: [...(it.entry !== null ? [{ k: "Reference price", v: px(it.entry), num: true }] : []), ...(it.stop !== null ? [{ k: "Stop", v: px(it.stop), num: true }] : []), ...(it.target !== null ? [{ k: "Target", v: px(it.target), num: true }] : []),
      ...(cf?.pnl_usd !== undefined ? [{ k: it.mode === "shadow" ? "Result if traded" : "Would have made", v: `${signedMoney(cf.pnl_usd)} · ${fmtR(cf.r_multiple)}`, num: true, tone: tone(cf.pnl_usd) }] : [])],
    notes: ex.detail ? [{ t: ex.detail, code: true }] : [], tradeId: it.trade_id, roomSignal: it.signal_id !== undefined && it.room ? it.signal_id : null };
}

/** 0050: a multi-day fill has no shadow price or fees unless the engine sends them (null, or a key left out): those
 *  lines are left out, never a dash. */
function fillSheet(it: Fill): RowSheet {
  const md = it.source === "multi_day", sold = it.side === "sell";
  const cost = it.shadow_px != null ? Math.abs(it.venue_px - it.shadow_px) * it.qty + (it.fees ?? 0) : null;
  return { ...blank(""), rule: it.strategy,
    rows: [{ k: sold ? "Sold" : "Bought", v: `${it.qty} at ${px(it.venue_px)}`, num: true }, ...(md ? [{ k: sold ? "Proceeds" : "Cost", v: money(it.qty * it.venue_px), num: true }] : []),
      ...(it.shadow_px != null ? [{ k: "Shadow price", v: px(it.shadow_px), num: true }] : []), ...(it.fees != null ? [{ k: "Fees", v: money(it.fees), num: true }] : []),
      ...(cost !== null ? [{ k: "Costs vs the shadow model", v: money(cost), num: true }] : []), { k: "Rule", v: ruleName(it.strategy) },
      ...(sold ? [{ k: "Why it sold", v: md ? fillWhy(it) : exitText(it.exit_reason) }] : []),
      ...(sold && (!md || it.pnl_usd != null) ? [{ k: "Result", v: signedMoney(it.pnl_usd), num: true, tone: tone(it.pnl_usd) }] : [])],
    notes: [{ t: fillLine(it) }], closed: md && sold, tradeId: it.trade_id };
}
