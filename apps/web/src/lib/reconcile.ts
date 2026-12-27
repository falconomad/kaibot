// M9 1.14 (#439): the engine's last ledger/broker check, as the heartbeat carries it (`detail.reconcile`,
// engine/reconcile.py `Reconciler.status`), and its differences in plain words. The owner sees the exact numbers
// before accepting; what the screen showed goes back with the command (`shown`), and the engine accepts only if it
// still finds exactly that at the broker.
import { brandText, NAME } from "../brand/brand";
import { type Close, cashBand } from "./accountread";
import { couldNot, writeFailed } from "./errorwords";
import { money } from "./fmt";
import { said } from "./writes";

export interface ReconDiff {
  kind: string; symbol: string | null;
  /** broker minus the books (shares, or dollars for cash). Null: this kind cannot be accepted. */
  offset: number | null;
  ledger: number | null; broker: number | null;
  ledgerChange: number | null; brokerChange: number | null; receivable: number | null;
  qty: number | null; side: string | null; error: string | null;
  /** #529: an unbooked fill's order, the shares the broker filled and the books hold, and whether its day is over. */
  coid: string | null; venue: number | null; booked: number | null; aged: boolean;
}
export interface ReconState {
  ok: boolean; ts: string | null; diffs: ReconDiff[]; more: number;
  refused: { ts: string | null; why: string } | null;
  /** R18-APP-3: the comparison at the last close, newer than the engine's own (closeState) */ close?: true;
}
export type UnbookedAction = "book" | "accept";
/** What goes back with the command: an accepted gap (0037), or the owner's word on an unbooked fill (#529, 0040). */
export type Shown = { kind: string; symbol: string | null; offset: number }
  | { kind: "unbooked"; symbol: string; coid: string; venue: number; booked: number; action: UnbookedAction };

const fin = (v: unknown): number | null => {
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" ? Number(v) : NaN;
  return Number.isFinite(n) ? n : null;
};
const str = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : null);

/** Null: the heartbeat says nothing (an engine before #439, or no check yet). Anything unreadable is left out, and a
 *  block that says "not ok" with no readable difference stays "not ok" (never shown as a match). */
export function reconcileFrom(detail: unknown): ReconState | null {
  const r = obj(obj(detail)?.reconcile);
  if (!r || typeof r.ok !== "boolean") return null;
  const diffs: ReconDiff[] = [];
  for (const x of Array.isArray(r.diffs) ? r.diffs : []) {
    const d = obj(x), kind = str(d?.kind);
    if (!d || !kind) continue;
    diffs.push({ kind, symbol: str(d.symbol), offset: kind === "quantity" || kind === "cash" ? fin(d.offset) : null,
      ledger: fin(d.ledger), broker: fin(d.broker), ledgerChange: fin(d.ledger_change), brokerChange: fin(d.broker_change),
      receivable: fin(d.receivable), qty: fin(d.qty) ?? (fin(d.venue) !== null && fin(d.booked) !== null ? fin(d.venue)! - fin(d.booked)! : null),
      side: str(d.side), error: str(d.error),
      coid: str(d.coid), venue: fin(d.venue), booked: fin(d.booked), aged: d.aged === true });
  }
  const ref = obj(r.refused);
  return { ok: r.ok && diffs.length === 0, ts: str(r.ts), diffs, more: Math.max(0, fin(r.more) ?? 0),
    refused: ref && str(ref.why) ? { ts: str(ref.ts), why: str(ref.why)! } : null };
}

/** R18-APP-3: a difference that the last close found and nothing cleared, where the engine's own comparison (its check-in, made at a start or at
 *  a session start) is older and agreed: until the engine compares again, the close's is what is known. Null: the engine's own stands. What
 *  the owner accepted is left out where the database says so (`left`), and a cash difference within what the engine lets pass. */
export function closeState(own: ReconState | null, close: Close | null | undefined, events?: readonly (Ev & { ts: string })[]): ReconState | null {
  const rec = close?.rec;
  if (!own?.ok || !close?.stands || !rec?.ts || !(Date.parse(rec.ts) > Date.parse(own.ts ?? ""))) return null;
  const left = rec.told?.ts === rec.ts ? obj(rec.told!.left) : null, held = obj(left?.positions), e = events?.find((x) => x.type === "ledger_mismatch" && x.payload?.ts === rec.ts);
  const cash = rec.cashDiff !== null && (!left || (left.cash_diff ?? null) !== null) && Math.abs(rec.cashDiff) > cashBand({ type: "", ts: "", payload: left ?? e?.payload });
  const none = { ledgerChange: null, brokerChange: null, receivable: null, qty: null, side: null, error: null, coid: null, venue: null, booked: null, aged: false };
  const diffs: ReconDiff[] = [...rec.diffs.filter((d) => !left || (held && d.symbol in held)).map((d) => ({ ...none, kind: "quantity", symbol: d.symbol, ledger: d.ledger, broker: d.broker,
    offset: d.ledger !== null && d.broker !== null ? d.broker - d.ledger : null })), ...(cash ? [{ ...none, kind: "cash", symbol: null, ledger: null, broker: null, offset: rec.cashDiff }] : [])];
  return { ok: false, ts: rec.ts, more: 0, refused: null, close: true, diffs: diffs.length ? diffs : [{ ...none, kind: "unknown", symbol: null, ledger: null, broker: null, offset: null }] };
}

type Ev = { type: string; run_id?: number | null; payload?: Record<string, unknown> | null };
/** Audit 8, E9-1: the stocks of these differences with an order of an earlier day whose end the engine has not read yet. The
 *  difference may be that order's fill. The engine says so in its alarm (`reconcile_blocked`, `unread_orders`), not in the
 *  heartbeat; `events`: newest first or not. A stock without a share difference now is left out: its order was read since. */
export function unreadIn(s: ReconState, events: (Ev & { ts: string })[] | undefined, runId: number): string[] {
  const last = (events ?? []).filter((e) => e.type === "reconcile_blocked" && (e.run_id ?? runId) === runId && obj(e.payload)?.when !== "accept_refused")
    .reduce<(Ev & { ts: string }) | null>((a, b) => (a && Date.parse(a.ts) >= Date.parse(b.ts) ? a : b), null);
  const list = obj(last?.payload)?.unread_orders;
  return s.ok || !Array.isArray(list) ? [] : [...new Set(list.map(str).filter((x): x is string => !!x && s.diffs.some((d) => d.kind === "quantity" && d.symbol === x)))];
}
/** What the sheet says of them: wait, and what accepting does all the same. */
export function unreadText(stocks: readonly string[]): string | null {
  if (!stocks.length) return null;
  const names = stocks.length === 1 ? stocks[0] : `${stocks.slice(0, -1).join(", ")} and ${stocks[stocks.length - 1]}`;
  return `Better wait: ${NAME} has not read yet how an order of an earlier day in ${names} ended, and the difference may be its fill. ${NAME} reads it again by itself. If you accept now, buys of ${names} still wait until the order is read.`;
}

/** Shares without a trailing ".000000": 8, 2.5, 0.333333. */
export const shares = (v: number) => { const s = String(Number(v.toFixed(6))); return `${s} ${Math.abs(v) === 1 ? "share" : "shares"}`; };

export interface DiffView { head: string; rows: [string, string][]; note: string; canAccept: boolean }

/** One difference: what the engine's books say, what the broker says, and the gap, in words. */
export function diffView(d: ReconDiff): DiffView {
  if (d.kind === "quantity" && d.ledger !== null && d.broker !== null && d.offset !== null) {
    const gap = d.broker - d.ledger;
    return { head: d.symbol ?? "A stock", canAccept: true,
      rows: [[`${NAME}'s books`, shares(d.ledger)], ["The broker", shares(d.broker)],
        ["Difference", `${shares(Math.abs(gap))} ${gap < 0 ? "fewer" : "more"} at the broker`]],
      note: "" };
  }
  if (d.kind === "cash" && d.ledgerChange !== null && d.brokerChange !== null && d.offset !== null) {
    const gap = d.brokerChange - d.ledgerChange;
    const rows: [string, string][] = [[`${NAME}'s books: cash change since the run began`, money(d.ledgerChange)],
      ["The broker: cash change since the run began", money(d.brokerChange)],
      ["Difference", `${money(Math.abs(gap))} ${gap < 0 ? "less" : "more"} at the broker`]];
    if (d.receivable) rows.splice(2, 0, ["Dividends owed, not paid yet (already left out)", money(d.receivable)]);
    return { head: "Cash", canAccept: true, rows, note: "" };
  }
  if (d.kind === "cash" && d.offset !== null && d.ledgerChange === null && d.brokerChange === null) return { head: "Cash", canAccept: false, note: "",
    rows: [["Difference", `${money(Math.abs(d.offset))} ${d.offset < 0 ? "less" : "more"} at the broker`]] };
  if (d.kind === "split_not_applied_at_venue") return { head: d.symbol ?? "A stock", canAccept: false,
    rows: d.ledger !== null && d.broker !== null ? [[`${NAME}'s books, after the split`, shares(d.ledger)], ["The paper account, still before it", shares(d.broker)]] : [],
    note: `A split is not applied in the paper account: Alpaca's paper accounts do not apply splits by themselves. Ask Alpaca support to apply it. Until then ${NAME} buys no more of this stock and sells at most the broker's shares. Other buys go on. Nothing to accept here.` };
  if (d.kind === "foreign_fill") return { head: d.symbol ?? "A stock", canAccept: false,
    rows: d.qty !== null ? [["Filled at the broker", `${d.side === "sell" ? "sold" : d.side === "buy" ? "bought" : "traded"} ${shares(d.qty)}`]] : [],
    note: `The broker filled an order ${NAME} doesn't know, placed by hand or by another program. New buys in this stock wait. If you accept a difference on this page, this one is accepted with it; otherwise it clears by itself after three days.` };
  if (d.kind === "unbooked" && isDecidable(d)) return { head: d.symbol!, canAccept: true,
    rows: [["Filled at the broker", shares(d.venue!)], [`In ${NAME}'s books`, shares(d.booked!)],
      ["Never reported", shares(d.venue! - d.booked!)]],
    note: "The broker says this order filled, but it never sent the report of the fill, not even by the next day. New buys in this stock wait until you decide." };
  if (d.kind === "unbooked") return { head: d.symbol ?? "A stock", canAccept: false,
    rows: d.qty !== null ? [["Filled, not in the books yet", shares(d.qty)]] : [],
    note: "A fill hasn't reached the books yet. New buys in this stock wait. It usually clears by itself within minutes and can't be accepted here." };
  if (d.kind === "unavailable") return { head: "The broker's account couldn't be read", canAccept: false, rows: [],
    note: `${NAME} couldn't compare its books with the broker, so new buys wait. It tries again every 15 minutes; nothing to accept.` };
  return { head: d.symbol ?? "A difference", canAccept: false, rows: [],
    note: "This difference can't be shown in full here, so it can't be accepted here." };
}

/** #529: an unbooked fill whose day is over, with every number the owner must see: it can be booked or accepted. */
const isDecidable = (d: ReconDiff) =>
  d.kind === "unbooked" && d.aged && !!d.symbol && !!d.coid && d.venue !== null && d.booked !== null && d.venue > d.booked;

/** The unbooked fills the owner decides on first (#529). While there are any, the sheet sends only them: booking one
 *  changes the books' shares and cash, so the other gaps are accepted afterwards, for what is left. */
export const unbookedOf = (s: ReconState): ReconDiff[] => s.diffs.filter(isDecidable);

/** What goes back with the command, exactly as it was displayed: the unbooked fills with the owner's choice (default
 *  "book") when there are any, otherwise every difference that can be accepted. */
export function shownOf(s: ReconState, choice: Record<string, UnbookedAction> = {}): Shown[] {
  const un = unbookedOf(s);
  if (un.length > 0) return un.map((d) => ({ kind: "unbooked" as const, symbol: d.symbol!, coid: d.coid!, venue: d.venue!,
    booked: d.booked!, action: choice[d.coid!] ?? "book" }));
  return s.diffs.filter((d) => diffView(d).canAccept).map((d) => ({ kind: d.kind, symbol: d.symbol, offset: d.offset as number }));
}

/** The whole list can be accepted from here: at least one acceptable difference, none hidden beyond the list. */
export const acceptable = (s: ReconState) => !s.ok && !s.close && s.more === 0 && shownOf(s).length > 0;

export const REASON_MIN = 3, REASON_MAX = 200;

/** R15-APP-1: no difference was found: the broker could not be read for the comparison. */
export const unreadBroker = (s: ReconState) => !s.ok && s.more === 0 && s.diffs.length > 0 && s.diffs.every((d) => d.kind === "unavailable");

/** R16-APP-5: only differences that hold buys of their own stock (engine/reconcile.py SYMBOL_ONLY): every other buy goes on. */
export const oneStock = (s: ReconState) => !s.ok && s.more === 0 && s.diffs.length > 0 && s.diffs.every((d) => ["split_not_applied_at_venue", "foreign_fill", "unbooked"].includes(d.kind) && !!d.symbol);
const stocksOf = (s: ReconState) => [...new Set(s.diffs.map((d) => d.symbol))].join(", ");
/** Second pass, R2: one of them is a fill that was never reported: the owner books it or accepts it (the engine's `aged`, #529). */
export const oneStockDecide = (s: ReconState) => oneStock(s) && s.diffs.some((d) => d.kind === "unbooked" && d.aged);

/** The safety-check row's one line. */
export function reconLine(s: ReconState): string {
  if (s.ok) return `${NAME}'s records match the broker`;
  if (unreadBroker(s)) return "The broker could not be read · no new buys until it can";
  if (oneStock(s)) return `${stocksOf(s)}: ${s.diffs.every((d) => d.kind === "split_not_applied_at_venue") ? "a split is not applied in the paper account" : oneStockDecide(s) ? "a fill was never reported, book it or accept it" : "a fill is not settled"} · no buys of ${stocksOf(s)}, other buys go on`;
  const n = s.diffs.length + s.more;
  return `${n === 1 ? "1 difference" : n > 1 ? `${n} differences` : "Differ"}${s.close ? " at the last close · compared again at the next session start" : " · new buys stopped"}`;
}

/** Why the engine said no to the last acceptance, in the owner's words. */
export function refusedText(why: string): string {
  if (/changed/.test(why)) return "The numbers changed after you looked, so nothing was accepted. Check the numbers below and accept again.";
  if (/healed/.test(why)) return "Part of the difference cleared by itself, so nothing was accepted. Check what is left and accept again.";
  if (/reason/.test(why)) return "The acceptance had no reason, so nothing was accepted.";
  return brandText(`Nothing was accepted: ${why}`);
}

/** Why the command could not be queued, in the owner's words. */
export function queueErrorText(e: unknown): string {
  const m = e instanceof Error ? e.message : String(e ?? "");
  if (/unknown command|command_kind_check/i.test(m)) return "This needs a database update that hasn't been applied yet (migration 0037). Nothing was sent.";
  if (/can be accepted/i.test(m)) return "This needs a database update that hasn't been applied yet (migration 0040). Nothing was sent.";
  if (/not authorised/i.test(m)) return "Only the owner can accept a difference. Nothing was sent.";
  return said(e, writeFailed(e, couldNot("Nothing was accepted", e)));
}
