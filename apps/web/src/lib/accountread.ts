// R15-APP-1: `account_clean: false` and `reconcile.ok: false` are also what an account that could not be read gives
// (engine/core.py check_account, engine/reconcile.py kind "unavailable"): nothing wrong was found then, kaibo reads again
// by itself, and the owner has nothing to do. In the first load (lib/derive.ts), so it stays small.
import { etParts } from "./freshness";
import { OPEN_MIN, addDays, closeMin, hm, isTradingDay } from "./nyse";
type Ev = { type: string; ts: string; run_id?: number | null; payload?: Record<string, unknown> | null };
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);

/** The last comparison found no difference: the broker could not be read for it. */
export function booksUnread(detail: unknown): boolean {
  const r = obj(obj(detail)?.reconcile), diffs = r?.diffs;
  return r?.ok === false && !r.more && Array.isArray(diffs) && diffs.length > 0 && diffs.every((d) => obj(d)?.kind === "unavailable");
}

/** The account could not be read, so nothing is known against it. The block says so; where an earlier one stands before it
 *  (a paused run), the newest of the two events does; without either, the comparison with the broker. */
export function accountUnread(detail: unknown, events?: readonly Ev[] | null): boolean {
  const d = obj(detail);
  if (d?.account_clean !== false) return false;
  if (d.entry_block === "account_unread" || d.entry_block === "account_not_clean") return d.entry_block === "account_unread";
  const last = (events ?? []).filter((e) => e.type === "account_not_clean" || (e.type === "engine_error" && obj(e.payload)?.step === "account_check"))
    .reduce<Ev | null>((a, b) => (a && Date.parse(a.ts) >= Date.parse(b.ts) ? a : b), null);
  return last ? last.type === "engine_error" : booksUnread(d);
}

/** R15-APP-3: the account itself takes no buys, and only the owner can end that: said beside the pot too. Null: neither. */
export function accountHolds(detail: unknown): string | null {
  const c = obj(detail)?.entry_block;
  return c === "account_restricted" ? "Alpaca restricts the paper account: no new buys" : c === "shorting_on" ? "Shorting is on in the paper account: no new buys" : null;
}

/** R16-APP-5: the last comparison found only differences that hold buys of their own stock (engine/reconcile.py SYMBOL_ONLY: a split
 *  the paper account has not applied, a fill not in the books, a fill of an order kaibo does not know). The engine stays active and
 *  buys the rest. Null: no such state (a share or cash difference, a failed read and a list cut short stop every buy). */
export function booksOneStock(detail: unknown): { stocks: string[]; split: boolean; /** the stocks with a fill that was never reported: the owner books it or accepts it (#529) */ decide: string[] } | null {
  const r = obj(obj(detail)?.reconcile), diffs = (Array.isArray(r?.diffs) ? r.diffs : []).map(obj);
  const own = (d: Record<string, unknown> | null) => ["split_not_applied_at_venue", "foreign_fill", "unbooked"].includes(d?.kind as string) && typeof d?.symbol === "string" && !!d.symbol;
  if (r?.ok !== false || r.more || !diffs.length || !diffs.every(own)) return null;
  return { stocks: [...new Set(diffs.map((d) => d!.symbol as string))], split: diffs.every((d) => d!.kind === "split_not_applied_at_venue"),
    decide: [...new Set(diffs.filter((d) => d!.kind === "unbooked" && d!.aged === true).map((d) => d!.symbol as string))] };
}
/** The same in a few words, for the state line and Safety's top. */
export function oneStockWords(x: { stocks: string[]; split: boolean; decide?: string[] }): string {
  const names = x.stocks.join(", ");
  return `${x.split ? `${names}: a split is not applied in the paper account` : x.decide?.length ? `${x.decide.join(", ")}: a fill was never reported, book it or accept it` : `books and broker differ in ${names} only`} · no buys of ${names}, other buys go on`;
}
/** The book's own comparison at the close (kb_book `reconciled`) says "not ok" of nothing but those stocks: no problem of the whole book.
 *  Cash beside them counts, unless the database says that all of that very close is explained (`told.known`: accepted,
 *  within what the engine lets pass, or said already by a comparison just before; the engine's own list, asked first, then names no cash). */
export const bookOneStock = (rec: { ok: boolean; ts?: string | null; cashDiff: number | null; diffs: { symbol: string }[]; told?: Told | null } | null | undefined, detail: unknown): boolean => {
  const one = booksOneStock(detail);
  return !!one && !!rec && !rec.ok && (!rec.cashDiff || (!!rec.told?.known && rec.told.ts === rec.ts)) && rec.diffs.length > 0 && rec.diffs.every((d) => one.stocks.includes(d.symbol));
};

/** The session an event stands in: the last one that had opened (before 09:30 ET it is still the one before). */
const session = (iso: string) => { const p = etParts(Date.parse(iso)); return back(p.min < OPEN_MIN ? addDays(p.date, -1) : p.date); };
const back = (d: string): string => (isTradingDay(d) ? d : back(addDays(d, -1)));
/** The cash difference that a comparison of the engine lets pass: its event carries it. */
export const cashBand = (e: Ev) => (typeof e.payload?.tolerance === "number" ? e.payload.tolerance : 1);
/** R18-APP-1: what the database says of the run's newest comparison of a close that found a difference (kb_book `reconciled.difference`, migration
 *  0129): `clear`: the owner accepted all of it; `accepted`: what he accepted and what still counted there, `at`. It counts only when
 *  every close since `since` found the same, so it serves each of those; `left`: the comparison without what is explained. Absent before 0129 and when the database could not work it out. */
export interface Told { ts: string; at: string; clear: boolean; /** nothing is left, some of it by the engine's own comparison (a split) */ known?: true; left?: unknown; accepted: { key: string; offset: number; since: string }[] }
export function parseTold(v: unknown): Told | null {
  const d = obj(v), text = (x: unknown): x is string => typeof x === "string" && !Number.isNaN(Date.parse(x));
  if (!d || !text(d.ts) || !text(d.at)) return null;
  return { ts: d.ts, at: d.at, clear: d.left === null && d.known === false, ...(d.left === null && d.known === true ? { known: true as const } : {}), ...(d.left ? { left: d.left } : {}), accepted: (Array.isArray(d.accepted) ? d.accepted : []).map(obj)
    .flatMap((x) => (x && typeof x.offset === "number" && text(x.since) ? [{ key: `${x.kind} ${x.symbol ?? ""}`, offset: x.offset, since: x.since }] : [])) };
}
/** What the owner accepted (`command_accept_reconcile`) and what still counts at `e`, the comparison of a close: is `gap` (broker minus
 *  books) of "kind stock" just that? The engine lets an accept expire at the next session start once the difference has healed
 *  and, from 28 Dec 2026 on, writes `reconcile_expired` (before: no event of that). So the newest accept counts only when it was made after the
 *  close of the session before, or when every close since then found the same difference (one that found none writes nothing). It ended
 *  too when the engine says so, names the difference as open again, or says something that cannot be read. The push has the same rule: migration 0128 notify_took.
 *  `told` has it from there, whatever the log's newest 80 lines still hold; the walk below is for a database without 0129. */
export function acceptedAt(e: Ev, events: readonly Ev[], told?: Told | null): (key: string, gap: number) => boolean {
  const past = events.filter((x) => (x.run_id ?? null) === (e.run_id ?? null) && Date.parse(x.ts) < Date.parse(e.ts)).sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts));
  const has = (v: unknown, key: string) => (Array.isArray(v) ? v : []).map(obj).find((d) => `${d?.kind} ${d?.symbol ?? ""}` === key);
  // an entry that does not say what it is about may be about this one
  const names = (v: unknown[], key: string) => v.map(obj).some((d) => typeof d?.kind !== "string" || `${d.kind} ${d.symbol ?? ""}` === key || (typeof (d.symbol ?? "") !== "string" && key.startsWith(`${d.kind} `)));
  const over = (x: Ev, key: string) => {
    const p = x.payload, v = x.type === "reconcile_blocked" ? p?.diffs : x.type !== "reconcile_expired" ? null : [p?.offsets, p?.diffs, p?.shown].find(Array.isArray) ?? true;
    return Array.isArray(v) ? names(v, key) : (v ?? null) !== null;
  };
  const same = (x: Ev, key: string, a: number, b: number) => Math.abs(a - b) <= (key === "cash " ? cashBand(x) : 1e-6);
  const closes = past.filter((x) => x.type === "ledger_mismatch" && !x.payload?.during);
  const held = (x: Ev, key: string, took: number) => {
    const c = x.payload?.cash_diff, p = obj(obj(x.payload?.positions)?.[key.slice(9)]);
    return key === "cash " ? typeof c === "number" && Math.abs(c) > cashBand(x) && same(x, key, c, took)
      : typeof p?.broker === "number" && typeof p.ledger === "number" && same(x, key, p.broker - p.ledger, took);
  };
  return (key, gap) => {
    const t = told?.accepted.find((x) => x.key === key && Date.parse(x.since) < Date.parse(e.ts) && Date.parse(e.ts) <= Date.parse(told.at));
    if (t && same(e, key, gap, t.offset)) return true;
    const a = past.filter((x) => x.type === "command_accept_reconcile" && has(x.payload?.shown, key)).pop(), took = has(a?.payload?.shown, key)?.offset;
    if (!a || typeof took !== "number") return false;
    const at = etParts(Date.parse(a.ts)), made = `${at.date} ${at.hm}`;
    if (!same(e, key, gap, took) || past.some((x) => Date.parse(x.ts) > Date.parse(a.ts) && over(x, key))) return false;
    for (let d = back(addDays(session(e.ts), -1)); `${d} ${hm(closeMin(d))}` > made; d = back(addDays(d, -1))) {
      const c = closes.filter((x) => session(x.ts) === d);
      if (!c.length || !c.every((x) => held(x, key, took))) return false;
    }
    return true;
  };
}
/** A comparison of a close with a part that cannot be read (the engine writes null for a cash it does not know): nothing explains it. */
export const closeUnread = (p: Ev["payload"]) => typeof (p?.cash_diff ?? 0) !== "number" || !obj(p?.positions ?? {});
type Rec = { ok: boolean; ts: string | null; cashDiff: number | null; diffs: { symbol: string; ledger: number | null; broker: number | null }[]; told?: Told | null };
/** The run's last comparison of a close, and whether a difference of it still stands (nothing below cleared it). */
export interface Close { rec: Rec; stands: boolean }
/** R17-APP-1: that comparison is of the last close, and the engine compares again at every start, at every session start and while they
 *  differ. It no longer stands when the engine's own newer comparison in this run agrees, or when it holds nothing but what the owner accepted and
 *  what still counts (acceptedAt): the engine sets that aside, but the comparison at the close does not know of it. `beat`: the engine's
 *  check-in; one without a comparison and one that disagrees clear nothing. A comparison made after the close, and the database's word that the
 *  owner accepted all of that very close (`told.clear`), stay true while the engine is off (R18, second person); the rest needs a fresh one. */
export function booksCleared(rec: Rec | null | undefined, beat: { ts: string; detail: unknown } | null | undefined, events: readonly Ev[] | null | undefined, now: number, runId?: number): boolean {
  const r = obj(obj(beat?.detail)?.reconcile), age = now - Date.parse(beat?.ts ?? "");
  if (!rec || rec.ok || r?.ok !== true) return false;
  if (rec.told?.clear && rec.told.ts === rec.ts) return true;
  if (!(age >= -30_000)) return false;  // a clock that runs ahead
  // R19: a newer run's comparison says nothing of this one's close. Outside a session the check-in names its run in the book's line only; with neither, as before
  const d = obj(beat?.detail), of = d?.run_id ?? obj(obj(d?.multi_day)?.book_line)?.run_id ?? runId;
  if ((runId === undefined || of === runId) && Date.parse(String(r.ts)) > Date.parse(rec.ts ?? "")) return true;
  if (!(age <= 90_000)) return false;
  const e = (events ?? []).find((x) => x.type === "ledger_mismatch" && x.payload?.ts === rec.ts && (runId === undefined || x.run_id === runId));
  if (!e || closeUnread(e.payload)) return false;
  const ok = acceptedAt(e, events ?? []), cash = Math.abs(rec.cashDiff ?? 0) > cashBand(e);
  return (cash || rec.diffs.length > 0) && rec.diffs.length < 50 && (!cash || ok("cash ", rec.cashDiff!))
    && rec.diffs.every((d) => d.broker !== null && d.ledger !== null && ok(`quantity ${d.symbol}`, d.broker - d.ledger));
}
