// Activity as data: the rows of what kaibo did and passed on, their words and their sheets. Both apps draw exactly
// this (pages/Activity.tsx, the phone app's ActivityScreen); lib/useActivity.ts reads the answers. Pure.
import { NAME } from "../brand/brand";
import type { Halt, TapeItem } from "./api";
import type { CaEvent } from "./corpactions";
import { fmtR, haltText } from "./derive";
import { type Unfilled, unfilledDetail, unfilledLine, unfilledNext, unfilledText } from "./unfilled";
import { haltTone, holdsNothing } from "./experiment";
import { causeText, exitText, ruleName } from "./explain";
import { explainSignal } from "./explaintrade";
import { clock, dateEt, day, money, ownTime, px, shares, signedMoney } from "./fmt";
import { type Plan, reasonText } from "./multiday";
import { STOP_ROW, STOP_TEXT, closeOver, leftOut, mayBuy, stateText } from "./planwords";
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
/** What stays the same of a row when it is read again: an open sheet follows its row by it (R41-PHONE-2). */
export const rowKey = (r: Row): string => (r.kind === "order" ? `order:${r.o.key}` : r.kind === "plan" ? `plan:${r.p.rule}:${r.ts}` : r.kind === "item" ? `item:${r.it.signal_id ?? r.ts}:${r.it.symbol}` : r.kind === "unf" ? `unf:${r.u.rule}:${r.u.symbol}:${r.ts}` : `${r.kind}:${r.ts}`);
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

function orderWhy(o: Order) {
  const f = o.fills.find((x) => x.exit_reason) ?? o.fills[0];
  return fillWhy(f);
}
/** #1325: the weekly decision as a row: what it sells and buys, and when the orders go out. */
export function planView(p: Plan): View {
  const sells = p.orders.filter((o) => o.action === "sell" || o.sharesTarget < o.sharesNow).map((o) => o.symbol);
  const buys = p.orders.filter((o) => o.action === "buy" || (o.action === "resize" && o.sharesTarget > o.sharesNow)).map((o) => o.symbol);
  const list = (xs: string[]) => (xs.length ? (xs.length > 6 ? `${xs.slice(0, 6).join(", ")} +${xs.length - 6}` : xs.join(", ")) : "none");
  const at = p.fillsAt ? ` · orders at the close of ${day(p.fillsAt)}` : "";
  const why = leftOut(p)?.short, left = why ? ` · ${why}` : "", may = mayBuy(p);
  // audit 8, round 13: before the send (10 minutes before the close of the send day) there are no orders yet, only names.
  // R6-APP-1: a list without names can still send orders, in a week that adjusts the sizes
  if (!p.orders.length) return { icon: "took", head: `Decided: ${ruleName(p.rule)}`, value: "", valueTone: "",
    line: p.sized ? `no orders${at.slice(9)}${left}` : p.stop && p.stop !== "paused" ? `${STOP_ROW[p.stop]} · no buys` : may.why && !p.sellSoon.length ? `${/ half /.test(may.why) ? "" : "nothing to sell · no buys: "}${may.why} · sizes may be adjusted${p.fillsAt ? ` at the close of ${day(p.fillsAt)}` : ""}`
      : p.sellSoon.length || p.buySoon?.length || may.text.length ? `sell ${list(p.sellSoon)} · ${may.names.length ? p.stop ? "no buys while the run is paused" : `may buy ${list(may.names)}${may.room ? ` as far as ${may.room}` : ""}` : may.text.length ? `no buys${may.why ? `: ${may.why}` : " as it stands"}` : "buy none"}${at}`
      : `nothing to sell or buy · sizes may be adjusted${p.fillsAt ? ` at the close of ${day(p.fillsAt)}` : ""}` };
  return { icon: "took", head: `Decided: ${ruleName(p.rule)}`,
    line: `sell ${list(sells)} · buy ${list(buys)}${at}${left}`, value: "", valueTone: "" };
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
    case "plan": return r.p.orders.some((o) => is(o.symbol)) || r.p.sellSoon.some(is) || !!r.p.limits?.some((l) => l.symbols.some(is)) || (!r.p.sized && !!r.p.buySoon?.some(is));
    default: return false;
  }
}

/** A corporate-action event as a row: its words come from lib/corpactions. */
export function caView(c: CaEvent): View {
  return { icon: c.icon, head: c.head, line: c.line, value: "", valueTone: "" };
}

/** #333: not filled at the close. */
export function unfView(u: Unfilled): View {
  return { icon: "skipped", head: u.symbol, line: unfilledLine(u), value: "", valueTone: "" };
}

const secEt = (iso: string) => new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(iso));
const secCet = (iso: string) => new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(iso));


/** The filter a row belongs under. */
export const kindOf = (r: Row): Filter => (r.kind === "order" || r.kind === "unf" ? "orders"
  : r.kind === "item" || r.kind === "plan" ? "decisions" : r.kind === "halt" ? "alerts"
  : r.kind === "ca" ? (r.c.type === "spin_off_adopted" ? "orders" : r.c.type === "multi_day_ca_skip" ? "decisions" : r.c.tone !== "note" ? "alerts" : "all") : "all");
/** The stock typed in the search, as a ticker; nothing usable is null. */
export const cleanSymbol = (v: string | null | undefined) => v?.trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, "").slice(0, 12) || null;
export const symbolOf = (r: Row) => (r.kind === "item" ? r.it.symbol : r.kind === "order" ? r.o.symbol : r.kind === "ca" ? r.c.symbol : r.kind === "unf" ? r.u.symbol : null);
export const viewOf = (r: Row): View => (r.kind === "halt"
  ? { icon: "halt", head: haltText(r.h), line: haltTone(r.h.kind) === "breach" ? "Limit or safety halt" : "Note", value: "", valueTone: "" }
  : r.kind === "ca" ? caView(r.c) : r.kind === "unf" ? unfView(r.u) : r.kind === "order" ? orderView(r.o) : r.kind === "plan" ? planView(r.p) : rowView(r.it));

/** One row as the list draws it, with its day's heading when it starts a day. */
export interface Shown { r: Row; v: View; symbol: string | null; side: "buy" | "sell" | "alert" | null;
  /** colour v6: a decision is blue, a halt or an alert amber (approved prototype); the words say which limit; null: the stock's own tile */ tone: "blue" | "amber" | "grey" | null;
  line: string; /** the viewer's own clock; New York's is in the row's sheet */ time: string;
  day: { date: string; sum: string | null } | null; last: boolean }

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
/** The list, day by day. `sums`: each send day's summary, left out while one stock is searched (it counts every stock). */
export function shownRows(rows: Row[], sums: Map<string, string>, symbol: string | null): Shown[] {
  return rows.map((r, i) => {
    const d = dateEt(r.ts), v = viewOf(r), sym = symbolOf(r);
    const first = !i || dateEt(rows[i - 1].ts) !== d;
    return { r, v, symbol: sym, side: r.kind === "order" ? r.o.side : r.kind === "ca" && r.c.tone === "alert" ? "alert" : null,
      tone: sym ? null : r.kind === "plan" ? "blue" : r.kind === "halt" || (r.kind === "ca" && r.c.tone !== "note") ? "amber" : "grey",
      line: cap(v.line), time: ownTime(r.ts),
      day: first ? { date: d, sum: (!symbol && sums.get(sessionOf(r.ts))) || null } : null,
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
  notes: { t: string; code?: boolean }[]; /** "The result of the holding is under Portfolio, Closed." */ closed: boolean; tradeId: number | null; roomSignal: number | null }
const blank = (title: string): RowSheet => ({ title, rule: null, text: [], rows: [], list: null, notes: [], closed: false, tradeId: null, roomSignal: null });
/** "Thu 19 Nov 18:15 (12:15 ET)": a row shows the viewer's time only, its sheet both. */
const when = (ts: string) => `${dateEt(ts)} ${clock(ts)}`;
export const CLOSED_NOTE = ["The result of the holding is under ", "Portfolio", ", Closed."] as const;

const fillLine = (it: Fill) => { const t = fillTime(it); return t.broker ? `Filled at the broker ${dateEt(t.ts)} ${secEt(t.ts)} ET (${secCet(t.ts)} CET)`
  : `Booked by ${NAME} ${dateEt(t.ts)} ${clock(t.ts)}. The broker's own fill time was not sent with this row; it can be a minute earlier.`; };

export function sheetOf(r: Row, now: Date = new Date()): RowSheet {
  if (r.kind === "halt") return blank(holdsNothing(r.h.kind) ? "Note" : "Halt");
  if (r.kind === "ca") return { ...blank(caView(r.c).head), text: [{ t: r.c.detail }], notes: [{ t: when(r.ts) }] };
  if (r.kind === "unf") { const u = r.u; return { ...blank(unfilledText(u)), text: [{ t: unfilledDetail(u) },
    { t: `${unfilledNext(u)} A near-close order that is not filled by the close expires.`, muted: true }],
    notes: [{ t: `${ruleName(u.rule)}${u.session ? ` · close of ${day(u.session)}` : ""} · reported ${dateEt(u.ts)} ${clock(u.ts)}` }] }; }
  if (r.kind === "plan") {
    const p = r.p, stop = p.sized || p.stop === "paused" ? undefined : p.stop, go = closeOver(p.fillsAt, now) ? "were due" : "go out", may = mayBuy(p);
    return { ...blank(planView(p).head),
      text: [{ t: `${ruleName(p.rule)} decided${p.decidedAfter ? ` after the close of ${day(p.decidedAfter)}` : ""}${p.fillsAt && !stop ? `; ${p.sized && !p.orders.length ? `it ${leftOut(p) || p.buySoon?.length ? "had" : "needed"} no orders` : p.orders.some((o) => o.state === "filled" || o.state === "part") && !p.orders.some((o) => ["planned", "working", "deferred"].includes(o.state)) ? "its orders went out" : `${p.sized ? "its" : "any"} orders ${go}`} at the close of ${day(p.fillsAt)}` : ""}.` },
        ...(leftOut(p)?.text ?? []).map((t) => ({ t })),
        ...(stop ? [{ t: STOP_TEXT[stop] }] : []),
        ...(!stop && !p.orders.length && p.sellSoon.length ? [{ t: `To sell: ${p.sellSoon.join(", ")}.` }] : []),
        ...(!p.sized && !stop ? [...(may.names.length ? [{ t: `${p.stop ? "No buy goes out until you resume. Then it may" : "May"} buy, best first, as far as ${may.room ?? "places and cash allow"}: ${may.names.join(", ")}.` }] : []), ...may.text.map((t) => ({ t })),
          { t: "How many shares is worked out just before the orders go out, 10 minutes before the close. At some decisions that also changes the shares of a stock it keeps.", muted: true }] : [])],
      notes: [...(p.note ? [{ t: p.note }] : []), { t: when(r.ts) }],
      list: p.orders.length ? { title: null, items: p.orders.map((o) => [`${o.action === "buy" ? "Buy" : o.sharesTarget === 0 ? "Sell" : o.sharesTarget > o.sharesNow ? "Add to" : "Trim"} ${o.symbol}`,
        `${sharesText(Math.abs(o.sharesTarget - o.sharesNow))}${o.why ? ` · ${o.action === "sell" || o.sharesTarget < o.sharesNow ? reasonText(o.why) : o.why.replace(/_/g, " ")}` : ""}`, stateText(o, p.fillsAt, now)]) } : null };
  }
  if (r.kind === "order") {
    const o = r.o, sold = o.side === "sell";
    if (o.fills.length === 1) { const s = fillSheet(o.fills[0]); return { ...s, title: orderView(o).head, closed: s.closed && !(o.left && o.pnl === null) }; }
    return { ...blank(orderView(o).head), rule: o.strategy,
      rows: [{ k: sold ? "Sold" : "Bought", v: `${sharesText(o.qty)} at ${px(o.avgPx)} average`, num: true }, { k: sold ? "Proceeds" : "Cost", v: money(o.value), num: true }, { k: "Rule", v: ruleName(o.strategy) },
        ...(sold ? [{ k: "Why it sold", v: orderWhy(o) }] : []), ...(sold && o.pnl !== null ? [{ k: "Result", v: signedMoney(o.pnl), num: true, tone: tone(o.pnl) }] : [])],
      list: { title: `${o.fills.length} fills`, items: o.fills.map((f) => { const t = fillTime(f); return ["", `${sharesText(f.qty)} at ${px(f.venue_px)}`, `${dateEt(t.ts)} ${secEt(t.ts)} ET (${secCet(t.ts)} CET)${t.broker ? "" : `, booked by ${NAME}`}`]; }) },
      closed: o.source === "multi_day" && sold && o.pnl === null && !o.left, tradeId: o.tradeId ?? null };
  }
  const it = r.it, ex = explainSignal(it, { taken: taken(it), roomWhy: roomWhy(it) });
  const cf = it.counterfactual ?? (!taken(it) ? it.room?.counterfactual ?? null : null);
  return { ...blank(rowView(it).head), rule: it.strategy, text: [{ t: ex.outcome }, { t: ex.saw, muted: true }],
    rows: [...(it.entry !== null ? [{ k: "Reference price", v: px(it.entry), num: true }] : []), ...(it.stop !== null ? [{ k: "Stop", v: px(it.stop), num: true }] : []), ...(it.target !== null ? [{ k: "Target", v: px(it.target), num: true }] : []),
      ...(cf?.pnl_usd !== undefined ? [{ k: it.mode === "shadow" ? "Result if traded" : "Would have made", v: `${signedMoney(cf.pnl_usd)} · ${fmtR(cf.r_multiple)}`, num: true, tone: tone(cf.pnl_usd) }] : [])],
    notes: [{ t: when(r.ts) }, ...(ex.detail ? [{ t: ex.detail, code: true }] : [])], tradeId: it.trade_id, roomSignal: it.signal_id !== undefined && it.room ? it.signal_id : null };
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
