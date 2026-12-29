// Results' "Download" as data (#1290): the month's statement, its rows and check in words, and the three CSV files. The
// web's components/Download.tsx saves a file in the browser; the phone app hands it to the share sheet.
import { useQuery } from "@tanstack/react-query";
import { NAME } from "../brand/brand";
import type { Run } from "./api";
import type { SeriesPoint } from "./book";
import { money } from "./fmt";
import { STALE } from "./poll";
import { resultsRpc } from "./resultsRpc";
import { type Statement, fillsCsv, monthWord, potCsv, statementCsv } from "./statement";

const usd = (v: number | null) => (v === null ? "—" : money(v));
const pctS = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(2)}%`);

export const useStatement = (run: Run, month: string | null) => useQuery({ queryKey: ["statement", run.id, month],
  queryFn: () => resultsRpc.statement(run.id, month ? `${month}-01` : null), staleTime: STALE.daily, retry: false });

export interface CsvFile { key: string; label: string; name: string; /** null: nothing in it yet, it cannot be pressed */ body: (() => string) | null }
/** The three files of the month in hand. */
export function statementFiles(run: Run, series: SeriesPoint[] | undefined, s: Statement | null): CsvFile[] {
  const pot = series?.some((p) => p.marked) ? series : null, at = `${NAME.toLowerCase()}-${run.id}`;
  const file = (what: string) => `${at}-${s?.month ?? "all"}-${what}.csv`;
  return [
    { key: "statement", label: "Statement (CSV)", name: file("statement"), body: s && (() => statementCsv(s)) },
    { key: "fills", label: `Fills (CSV)${s ? ` · ${s.fills.length}` : ""}`, name: file("fills"), body: s && s.fills.length ? () => fillsCsv(s) : null },
    { key: "pot", label: "Pot by day (CSV)", name: `${at}-pot-by-day.csv`, body: pot && (() => potCsv(pot)) },
  ];
}
/** The months to choose from, the one in hand first when the list lacks it. */
export const statementMonths = (s: Statement) => (s.months.includes(s.month) ? s.months : [s.month, ...s.months]);
export const DOWNLOAD_WORDS = { title: "Download", sheet: "The month's statement", open: "See the statement", openSub: "Any month", files: "CSV files", filesSub: "Statement, fills, pot by day", none: "The monthly statement is not available yet.", month: "Month" } as const;
export const monthSoFar = (s: Statement, over = false) => `${monthWord(s.month)}${s.closed || over ? "" : " so far"}`;

/** `over`: the run ended or is a replay (useResults.runOver), so its month is not "so far". */
/** The statement in rows and sentences; `sub`: a part of the row above it. */
export function statementView(s: Statement, over = false) {
  if (!s.sessions) return { empty: `No closed session in ${monthWord(s.month)}.` } as const;
  return {
    empty: null, head: `${monthSoFar(s, over)} · ${s.sessions} session${s.sessions === 1 ? "" : "s"}`,
    rows: [
      { k: "Start value", v: usd(s.startUsd) }, { k: "Deposits, withdrawals", v: usd(s.depositsUsd - s.withdrawalsUsd), note: "(paper)" }, { k: "Result", v: usd(s.pnlUsd) },
      { k: "From sales", v: usd(s.realizedUsd), sub: true }, { k: "From dividends", v: usd(s.dividendsUsd), sub: true }, { k: "Stocks still held", v: usd(s.heldChangeUsd), sub: true },
      { k: "End value", v: usd(s.endUsd) }, { k: "Bought", v: usd(s.boughtUsd) }, { k: "Sold", v: usd(s.soldUsd) }, { k: "Costs", v: usd(s.feesUsd) },
      { k: "SPY", v: pctS(s.spyRet) }, { k: "Same amount in SPY", v: pctS(s.sameSpyRet) },
    ] as { k: string; v: string; note?: string; sub?: boolean }[],
    check: `${s.reconciles === true ? "Adds up to the ledger to the cent."
      : s.reconciles === false ? `Does not add up to the ledger: ${usd(s.diffUsd)} differs${s.breaks.length ? ` (the start value of ${s.breaks.map((b) => b.session).join(", ")} is not the close before)` : ""}.`
      : "Not checked."}${s.cashDiffUsd !== null && Math.abs(s.cashDiffUsd) >= 0.01 ? ` The cash differs from the fills by ${usd(s.cashDiffUsd)} (the paper venue's own fees and rounding).` : ""}`,
    off: s.reconciles === false,
    corporate: s.corporate.length ? `Corporate actions: ${s.corporate.map((c) => `${c.symbol ?? ""} ${c.type.replace(/_/g, " ")} (${c.session})`.trim()).join("; ")}.` : null,
  } as const;
}
