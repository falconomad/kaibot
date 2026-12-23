// #1290 (audit 4 P-7): the monthly statement of the pot and the CSV downloads (kb_statement, migration 0078). Pure but
// for `download`: unit-tested in statement.test.ts. Every field is untrusted jsonb: parsed here, written to CSV with
// every cell quoted where it needs it and a leading = + - @ neutralised (a spreadsheet must not run a cell).
import type { SeriesPoint } from "./book";

export interface StatementFill {
  ts: string; filledAt: string | null; session: string; rule: string | null; symbol: string; side: "buy" | "sell";
  qty: number; px: number; valueUsd: number; feesUsd: number; orderId: string | null; reason: string | null;
}
export interface Statement {
  month: string; from: string; to: string; closed: boolean; months: string[]; sessions: number;
  first: string | null; last: string | null;
  startUsd: number | null; endUsd: number | null; depositsUsd: number; withdrawalsUsd: number; pnlUsd: number | null;
  realizedUsd: number | null; dividendsUsd: number | null; heldChangeUsd: number | null; feesUsd: number | null;
  boughtUsd: number | null; soldUsd: number | null; spyRet: number | null; sameSpyRet: number | null; sameSpyUsd: number | null;
  reconciles: boolean | null; diffUsd: number | null; breaks: { session: string; diffUsd: number }[];
  cashDiffUsd: number | null; fills: StatementFill[];
  corporate: { session: string; type: string; symbol: string | null; detail: string | null }[];
}

const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const n = (v: unknown) => { const x = typeof v === "number" ? v : typeof v === "string" && v.trim() ? Number(v) : NaN; return Number.isFinite(x) ? x : null; };
const iso = (v: unknown) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v) ? v.slice(0, 10) : null);
const str = (v: unknown, max = 120) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);

/** kb_statement's answer; null when the function is not in the database yet or the answer does not parse. */
export function parseStatement(raw: unknown): Statement | null {
  const r = obj(raw);
  const month = typeof r?.month === "string" && /^\d{4}-\d{2}$/.test(r.month) ? r.month : null;
  const from = iso(r?.from), to = iso(r?.to);
  if (!r || !month || !from || !to) return null;
  const check = obj(r.check), cash = obj(r.cash_check);
  const fills: StatementFill[] = (Array.isArray(r.fills) ? r.fills : []).slice(0, 5000).flatMap((x) => {
    const f = obj(x); const session = iso(f?.session); const symbol = str(f?.symbol, 12);
    const qty = n(f?.qty), px = n(f?.px);
    if (!f || !session || !symbol || (f.side !== "buy" && f.side !== "sell") || qty === null || px === null) return [];
    return [{ ts: typeof f.ts === "string" ? f.ts : session, filledAt: str(f.filled_at, 40), session, rule: str(f.rule, 80), symbol,
      side: f.side, qty, px, valueUsd: n(f.value_usd) ?? Math.round(qty * px * 100) / 100, feesUsd: n(f.fees_usd) ?? 0,
      orderId: str(f.order_id, 80), reason: str(f.reason, 60) }];
  });
  return {
    month, from, to, closed: r.closed === true, sessions: n(r.sessions) ?? 0, first: iso(r.first), last: iso(r.last),
    months: (Array.isArray(r.months) ? r.months : []).filter((m): m is string => typeof m === "string" && /^\d{4}-\d{2}$/.test(m)).slice(0, 240),
    startUsd: n(r.start_usd), endUsd: n(r.end_usd), depositsUsd: n(r.deposits_usd) ?? 0, withdrawalsUsd: n(r.withdrawals_usd) ?? 0,
    pnlUsd: n(r.pnl_usd), realizedUsd: n(r.realized_usd), dividendsUsd: n(r.dividends_usd), heldChangeUsd: n(r.held_change_usd),
    feesUsd: n(r.fees_usd), boughtUsd: n(r.bought_usd), soldUsd: n(r.sold_usd),
    spyRet: n(r.spy_ret), sameSpyRet: n(r.same_spy_ret), sameSpyUsd: n(r.same_spy_usd),
    reconciles: typeof check?.reconciles === "boolean" ? check.reconciles : null, diffUsd: n(check?.diff_usd),
    breaks: (Array.isArray(r.breaks) ? r.breaks : []).flatMap((x) => {
      const b = obj(x); const s = iso(b?.session); const d = n(b?.diff_usd);
      return s && d !== null ? [{ session: s, diffUsd: d }] : [];
    }),
    cashDiffUsd: n(cash?.diff_usd), fills,
    corporate: (Array.isArray(r.corporate_actions) ? r.corporate_actions : []).flatMap((x) => {
      const c = obj(x); const s = iso(c?.session); const t = str(c?.type, 60);
      return c && s && t ? [{ session: s, type: t, symbol: str(c.symbol, 12), detail: str(c.detail, 300) }] : [];
    }),
  };
}

/** One CSV cell: quoted when it holds a comma, a quote or a line break; a text starting with = + - @ gets a leading
 *  apostrophe (CSV injection), numbers are written as they are. */
export function cell(v: string | number | boolean | null | undefined): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") return Number.isFinite(v) ? String(v) : "";
  if (typeof v === "boolean") return v ? "true" : "false";
  const s = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v;
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}
export const csv = (rows: (string | number | boolean | null | undefined)[][]) => rows.map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";

/** The CSV of fills: one row per fill, with a totals row the statement's figures equal. */
export function fillsCsv(s: Statement): string {
  const rows: (string | number | null)[][] = [["session", "time", "symbol", "side", "shares", "price", "value_usd", "costs_usd", "rule", "order_id", "reason"]];
  for (const f of s.fills) rows.push([f.session, f.filledAt ?? f.ts, f.symbol, f.side, f.qty, f.px, f.valueUsd, f.feesUsd, f.rule, f.orderId, f.reason]);
  const sum = (side: "buy" | "sell") => Math.round(s.fills.filter((f) => f.side === side).reduce((a, f) => a + f.valueUsd, 0) * 100) / 100;
  rows.push(["total bought", null, null, "buy", null, null, sum("buy"), null, null, null, null]);
  rows.push(["total sold", null, null, "sell", null, null, sum("sell"), null, null, null, null]);
  rows.push(["total costs", null, null, null, null, null, null, Math.round(s.fills.reduce((a, f) => a + f.feesUsd, 0) * 100) / 100, null, null, null]);
  return csv(rows);
}

/** The statement as a two-column CSV (what a printed statement says, in rows). */
export function statementCsv(s: Statement): string {
  const rows: (string | number | boolean | null)[][] = [["item", "value"],
    ["month", s.month], ["first session", s.first], ["last session", s.last], ["month closed", s.closed],
    ["start value usd", s.startUsd], ["deposits usd", s.depositsUsd], ["withdrawals usd", s.withdrawalsUsd],
    ["result usd", s.pnlUsd], ["of which sold usd", s.realizedUsd], ["of which dividends usd", s.dividendsUsd],
    ["of which stocks still held usd", s.heldChangeUsd], ["end value usd", s.endUsd],
    ["reconciles to the ledger", s.reconciles], ["difference usd", s.diffUsd],
    ["bought usd", s.boughtUsd], ["sold usd", s.soldUsd], ["costs usd", s.feesUsd],
    ["SPY return", s.spyRet], ["same amount in SPY return", s.sameSpyRet], ["same amount in SPY usd", s.sameSpyUsd],
    ["fills", s.fills.length], ["cash against fills, difference usd", s.cashDiffUsd]];
  for (const b of s.breaks) rows.push([`start value differs from the previous close on ${b.session}, usd`, b.diffUsd]);
  for (const c of s.corporate) rows.push([`corporate action ${c.session} ${c.symbol ?? ""}`.trim(), `${c.type}${c.detail ? `: ${c.detail}` : ""}`]);
  return csv(rows);
}

/** The pot by day (kb_equity_series, already loaded by the page): one row per closed session. */
export function potCsv(series: SeriesPoint[]): string {
  return csv([["session", "pot_usd"], ...series.filter((p) => p.marked).map((p) => [p.session, p.closeEquity])]);
}

/** "December 2026" for "2026-12". */
export const monthWord = (m: string) => new Date(`${m}-15T12:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });

/** Hands a CSV to the browser as a file (a Blob URL, revoked after the click). */
export function download(name: string, body: string, type = "text/csv"): void {
  const url = URL.createObjectURL(new Blob([body], { type: `${type};charset=utf-8` }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.rel = "noopener";
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
