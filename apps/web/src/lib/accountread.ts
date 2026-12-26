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
