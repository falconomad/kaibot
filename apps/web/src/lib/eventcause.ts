// R16-APP-2: three events have one label for their type (engine/event_names.py) that names the wrong cause for some of what they
// carry. Their words by what the event itself says, as the push says them (0126 kaibot.notify_safety_text), for "Since you last
// looked" (lib/sincelast.ts) and Safety's log (lib/safetyview.ts eventText). Pure and small: it loads with either.
import { type Told, acceptedAt, booksOneStock, cashBand, closeUnread, oneStockWords } from "./accountread";
import { EVENT_LABELS } from "./eventNames";
import { ruleName } from "./explain";
type P = Record<string, unknown> | null | undefined;
const kinds = (p: P) => (Array.isArray(p?.diffs) ? p.diffs.map((d) => (d && typeof d === "object" ? (d as { kind?: unknown }).kind : null)) : []);

type Ev = { type: string; ts: string; run_id?: number | null; payload?: P };
/** The stocks a `stop_not_judged` names, in the order of the alphabet as the push has them (0128 notify_safety_text). */
export const unjudged = (p: P): string[] => (p?.stocks && typeof p.stocks === "object" && !Array.isArray(p.stocks) ? Object.keys(p.stocks).filter((s) => /\w/.test(s)).sort() : []);
/** R17-APP-4: what came before an event: the log it stands in, and the engine's last check-in (a split is written to the log once, and
 *  the log keeps its newest 80 lines). `told`: what the database says of the accepts. */
export type Before = { events?: readonly Ev[] | null; detail?: unknown; told?: Told | null };
const num = (x: unknown): x is number => typeof x === "number" && Number.isFinite(x);
const same = (a: number, b: number) => Math.abs(a - b) < 1e-6;

/** R17-APP-4: the comparison at the close names shares and cash and no cause. Null: a difference nobody has explained. */
function closeCause(e: Ev, before: Before): { text: string; found: boolean } | null {
  const past = (before.events ?? []).filter((x) => (x.run_id ?? null) === (e.run_id ?? null) && Date.parse(x.ts) < Date.parse(e.ts)), p = e.payload;
  const took = acceptedAt(e, past, before.told), pos = Object.entries((p?.positions ?? {}) as Record<string, { ledger?: unknown; broker?: unknown } | null>);
  const last = past.filter((x) => x.type === "reconcile_blocked" && x.payload?.when !== "accept_refused" && kinds(x.payload).some((k) => k !== "unavailable"))
    .reduce<Ev | null>((a, b) => (a && Date.parse(a.ts) >= Date.parse(b.ts) ? a : b), null);
  const now = (before.detail as { reconcile?: P } | null | undefined)?.reconcile;
  const splits = [last?.payload, now].flatMap((x) => (Array.isArray(x?.diffs) ? x.diffs : []) as Record<string, unknown>[]).filter((d) => d?.kind === "split_not_applied_at_venue");
  if (p?.during || closeUnread(p) || (!pos.length && !p?.cash_diff)) return null;
  if (num(p?.cash_diff) && Math.abs(p.cash_diff) > cashBand(e) && !took("cash ", p.cash_diff)) return null;
  const split: string[] = [];
  for (const [s, x] of pos) {
    const l = x?.ledger, b = x?.broker;
    if (!num(l) || !num(b)) return null;
    // the engine's own test (engine/reconcile.py split_not_applied): the broker's shares times the ratio, or that in whole shares
    if (splits.some((d) => d.symbol === s && num(d.ratio) && b > 0 && (same(b * d.ratio, l) || same(Math.floor(b * d.ratio + 1e-9), l)))) split.push(s);
    else if (!took(`quantity ${s}`, b - l)) return null;
  }
  return { text: split.length ? oneStockWords({ stocks: split, split: true }) : "Books differ from the broker by what you accepted", found: false };
}

/** Null: the type's own label is right. `found: false`: nothing wrong was found, so the line is no alarm. */
export function causeText(e: Ev, before: Before = {}): { text: string; found: boolean } | null {
  const { type, payload: p } = e;
  // the broker could not be read for the comparison: no difference was seen (engine/reconcile.py kind "unavailable")
  if (type === "reconcile_blocked" && kinds(p).length > 0 && kinds(p).every((k) => k === "unavailable") && !p?.more)
    return { text: "The broker could not be read: new buys wait", found: false };
  // R17-APP-4: only buys of those stocks wait (the state line's words): not "new buys stopped"
  const one = type === "reconcile_blocked" ? booksOneStock({ reconcile: { ...p, ok: false } }) : null;
  if (one) return { text: oneStockWords(one), found: false };
  if (type === "ledger_mismatch") return closeCause(e, before);
  // the morning's check of the pot (engine/book_risk.py _book_doubt): prices are one of its reasons
  if (type === "multi_day_book_unchecked" && typeof p?.why === "string") {
    const names = Array.isArray(p.symbols) ? p.symbols.filter((x) => typeof x === "string").join(", ") : "", why = p.why;
    const text = !names ? null : why.startsWith("a corporate action today") ? `${names}: a split or another company event today`
      : why.startsWith("shares differ") ? `${names}: shares differ from the broker` : null;
    return text ? { text: `${text} (the last close price is used)`, found: true } : null;
  }
  if (type === "multi_day_error") {
    const n = Number(p?.count);
    const text = p?.step === "send_window_over" ? "The send window ended before every order went out"
      : p?.step === "sale_unsent" ? `${Number.isFinite(n) && n > 0 ? n : "A"} due sale${n === 1 || !(n > 0) ? "" : "s"} not sent in the window`
      : p?.step === "pass_cap" ? "Some buys were held back: the send reached its cap"
      : p?.step === "presend_quotes" ? "Some prices could not be read before the send" : null;
    return text ? { text, found: true } : null;
  }
  // R17-QA-3: which stocks (engine/live_daily.py _not_judged); the registry's own words
  if (type === "stop_not_judged") {
    const s = unjudged(p);
    return s.length ? { text: `${EVENT_LABELS[type]} (${s.slice(0, 5).join(", ")}${s.length > 5 ? ` and ${s.length - 5} more` : ""})`, found: true } : null;
  }
  // R17-APP-2: said each morning of a run on a retired rule (engine/live_daily.py say_retired); every other "no decision" keeps its label
  if (type === "multi_day_no_decision" && typeof p?.reenable === "string")
    return { text: `${typeof p.strategy === "string" ? ruleName(p.strategy) : "The rule"} is retired: it buys nothing until you switch it back on`, found: true };
  // the label names the daily prices; these two waits have another cause (engine/live_daily.py OPEN_UNREAD and the sales already made)
  if (type === "multi_day_waiting" && typeof p?.why === "string") {
    const text = p.why.startsWith("not sent: the sale of") ? "A sale was not sent again: very likely it was already made"
      : p.why.startsWith("open orders unreadable") ? "Open orders could not be read at the send: buys wait, sales go out" : null;
    return text ? { text, found: true } : null;
  }
  // the send holds its buys while it does not know that shorting is off: here it could not ask (engine/live_daily.py `why`)
  if (type === "multi_day_shorting_on" && typeof p?.why === "string" && /could not be read/.test(p.why))
    return { text: "The paper account could not be read at the send: buys held back", found: false };
  return null;
}
