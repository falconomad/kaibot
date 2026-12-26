// R15-APP-1: `account_clean: false` and `reconcile.ok: false` are also what an account that could not be read gives
// (engine/core.py check_account, engine/reconcile.py kind "unavailable"): nothing wrong was found then, kaibo reads again
// by itself, and the owner has nothing to do. In the first load (lib/derive.ts), so it stays small.
type Ev = { type: string; ts: string; payload?: Record<string, unknown> | null };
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
/** The book's own comparison at the close (kb_book `reconciled`) says "not ok" of nothing but those stocks: no problem of the whole book. */
export const bookOneStock = (rec: { ok: boolean; cashDiff: number | null; diffs: { symbol: string }[] } | null | undefined, detail: unknown): boolean => {
  const one = booksOneStock(detail);
  return !!one && !!rec && !rec.ok && !rec.cashDiff && rec.diffs.length > 0 && rec.diffs.every((d) => one.stocks.includes(d.symbol));
};
