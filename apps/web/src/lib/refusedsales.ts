// R49-WEB-1: a sale the broker refused all through a send window (the engine's `multi_day_sale_refused`). It goes out again at
// the next session. For Safety's alarm row and the "Next" line of both apps; pure.
interface Ev { type: string; ts: string; run_id?: number | null; payload?: Record<string, unknown> | null }
export interface RefusedSales { session: string; names: string[]; /** the broker's words */ why: string | null }

/** The newest one, of one rule or of all; null once a later session has closed without another refusal. */
export function refusedSales(events: readonly Ev[] | null | undefined, rule?: string): RefusedSales | null {
  const all = events ?? [], e = all.filter((x) => x.type === "multi_day_sale_refused").sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts))[0];
  const session = e?.payload?.session;
  if (!e || typeof session !== "string") return null;
  if (all.some((x) => x.type === "session_end" && x.run_id === e.run_id && typeof x.payload?.day === "string" && x.payload.day > session)) return null;
  const sales = (Array.isArray(e.payload?.sales) ? e.payload.sales : []).filter((x): x is unknown[] => Array.isArray(x) && typeof x[1] === "string" && (!rule || x[0] === rule));
  const why = sales[0]?.[3];
  return sales.length ? { session, names: [...new Set(sales.map((x) => x[1] as string))].sort(), why: typeof why === "string" && why.trim() ? why : null } : null;
}
