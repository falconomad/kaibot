// The kb_* answers the native app reads, built on any client that can call an RPC. Same function names, arguments and
// numeric fix-ups as the web's `api` (apps/web/src/lib/api.ts), which builds its client from Vite's env and so cannot be
// imported by the app. When the web lanes settle, the web's `api` is rebuilt on this module (issue in M33).
//
// Every call goes through an owner-checked kb_* function: nothing here reads a table, and nothing here writes.
import { parseBook, parseSeries } from "./book";
import { coerce } from "./coerce";
import type { Health, Me, Overview, Run } from "./types";

/** What a Supabase PostgREST client's `rpc` answers. */
export interface RpcAnswer { data: unknown; error: { message: string; code?: string } | null }
export type RpcCall = (fn: string, args?: Record<string, unknown>) => PromiseLike<RpcAnswer>;

/** A kb_* error, with Postgres' or PostgREST's code kept (42501: not allowed; PGRST202: no such function). */
export class KbError extends Error {
  code?: string;
  constructor(message: string, code?: string) { super(message); this.name = "KbError"; this.code = code; }
}

/** A function the database does not have yet (a migration not applied): the web's `optional` reads it as "not yet". */
export function isMissingFunction(e: unknown): boolean {
  const x = e as { code?: string; message?: string } | null;
  return x?.code === "PGRST202" || x?.code === "42883"
    || /could not find the function|function .* does not exist/i.test(String(x?.message ?? ""));
}

const num = (v: unknown) => (v === null || v === undefined ? null : Number(v));
const fixRun = (r: Run): Run => ({ ...r, amount_usd: Number(r.amount_usd), peak_equity: num(r.peak_equity) });

export function makeKbApi(call: RpcCall) {
  async function rpc<T>(fn: string, args?: Record<string, unknown>): Promise<T> {
    const { data, error } = await call(fn, args);
    if (error) throw new KbError(error.message, error.code);
    return data as T;
  }
  async function optional<T>(f: () => Promise<T>): Promise<T | null> {
    try { return await f(); } catch (e) { if (isMissingFunction(e)) return null; throw e; }
  }
  return {
    me: () => optional(() => rpc<Me>("kb_me")),
    runs: async () => (await rpc<Run[]>("kb_runs")).map(fixRun),
    overview: async (run: number): Promise<Overview> => {
      const o = await rpc<Overview>("kb_overview", { p_run: run });
      const ledger = o.ledger ? { ...o.ledger, cash: Number(o.ledger.cash), equity_venue: Number(o.ledger.equity_venue),
        equity_shadow: Number(o.ledger.equity_shadow) } : null;
      return { ...o, ledger, run: fixRun(o.run), daily: o.daily.map((d) => ({ ...d, pnl: Number(d.pnl), pnl_venue: Number(d.pnl_venue),
        pnl_shadow: Number(d.pnl_shadow), spy_ret: num(d.spy_ret) })) };
    },
    book: async (run: number) => parseBook(await rpc<unknown>("kb_book", { p_run: run, p_session: null }), run),
    equitySeries: async (run: number) => parseSeries(await rpc<unknown>("kb_equity_series", { p_run: run, p_from: null, p_to: null })),
    health: async () => coerce(await rpc<Health>("kb_health")),
  };
}
export type KbApi = ReturnType<typeof makeKbApi>;
