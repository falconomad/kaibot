// #1290 (audit 4 P-7): Results, block 7 "Download" (docs/design/results_page.md): the month's statement, which must
// add up to the ledger (start + deposits - withdrawals + result = end, kb_statement's check), and three CSV files:
// the statement, its fills and the pot by day. Shown for every run with a ledger (also a past run: section 4).
// The dashboard is the owner's only (main.tsx); kb_statement is owner-only in the database too (migration 0078).
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Run } from "../lib/api";
import type { SeriesPoint } from "../lib/book";
import { money } from "../lib/fmt";
import { STALE } from "../lib/poll";
import { download, fillsCsv, monthWord, parseStatement, potCsv, statementCsv, type Statement } from "../lib/statement";
import { ErrorState } from "./States";
import { NAME } from "../brand/brand";
import { resultsRpc } from "../lib/resultsRpc";
import { TChip, TONE_ICON } from "./Tone";

const usd = (v: number | null) => (v === null ? "—" : money(v));
const pctS = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(2)}%`);

const useStatement = (run: Run, month: string | null) => useQuery({ queryKey: ["statement", run.id, month],
  queryFn: () => resultsRpc.statement(run.id, month ? `${month}-01` : null), staleTime: STALE.daily, retry: false });

/** The three files of the month in hand; one that has nothing in it yet cannot be pressed. */
function Files({ run, series, s }: { run: Run; series: SeriesPoint[] | undefined; s: Statement | null }) {
  const pot = series?.some((p) => p.marked) ? series : null;
  const file = (what: string) => `${NAME.toLowerCase()}-${run.id}-${s?.month ?? "all"}-${what}.csv`;
  return (
    <div className="res-dl-btns">
      <button type="button" disabled={!s} onClick={() => s && download(file("statement"), statementCsv(s))}>Statement (CSV)</button>
      <button type="button" disabled={!s || !s.fills.length} onClick={() => s && download(file("fills"), fillsCsv(s))}>
        Fills (CSV){s ? ` · ${s.fills.length}` : ""}</button>
      <button type="button" disabled={!pot} onClick={() => pot && download(`${NAME.toLowerCase()}-${run.id}-pot-by-day.csv`, potCsv(pot))}>Pot by day (CSV)</button>
    </div>
  );
}

/** Results' last card (approved prototype, colour v6): the newest month's files at once; the statement itself, and the
 *  other months, open in the sheet (DownloadBlock below, which shares this query). */
export function DownloadCard({ run, series, onOpen }: { run: Run; series: SeriesPoint[] | undefined; onOpen: () => void }) {
  const q = useStatement(run, null);
  const s = parseStatement(q.data);
  return (
    <section className="card res-dl tfill t-cyan" aria-labelledby="dlc-h">
      <div className="res-dl-head"><TChip d={TONE_ICON.download} /><h2 id="dlc-h">Download</h2>{s && <span className="muted">{monthWord(s.month)}{s.closed ? "" : " so far"}</span>}</div>
      {q.isError && <ErrorState compact what="The statement" error={q.error} retry={() => q.refetch()} />}
      <Files run={run} series={series} s={s} />
      <button type="button" className="linkish" aria-haspopup="dialog" onClick={onOpen}>See the statement, any month</button>
    </section>
  );
}

export function DownloadBlock({ run, series }: { run: Run; series: SeriesPoint[] | undefined }) {
  const [month, setMonth] = useState<string | null>(null);
  const q = useStatement(run, month);
  const s = parseStatement(q.data);
  return (
    <section className="card res-dl" aria-labelledby="dl-h">
      <h2 id="dl-h">Download</h2>
      {q.isError && <ErrorState compact what="The statement" error={q.error} retry={() => q.refetch()} />}
      {q.isPending && <span className="sk sk-line" role="status" aria-label="Loading" />}
      {!q.isPending && !q.isError && !s && <p className="muted res-note">The monthly statement is not available yet.</p>}
      {s && (<>
        <label className="res-dl-month">Month{" "}
          <select value={s.month} onChange={(e) => setMonth(e.target.value)}>
            {(s.months.includes(s.month) ? s.months : [s.month, ...s.months]).map((m) => <option key={m} value={m}>{monthWord(m)}</option>)}
          </select>
        </label>
        <StatementView s={s} />
      </>)}
      <Files run={run} series={series} s={s} />
    </section>
  );
}

export function StatementView({ s }: { s: Statement }) {
  if (!s.sessions) return <p className="muted res-note">No closed session in {monthWord(s.month)}.</p>;
  return (
    <>
      <p className="muted res-note">{monthWord(s.month)}{s.closed ? "" : " so far"} · {s.sessions} session{s.sessions === 1 ? "" : "s"}</p>
      <dl className="res-dl-figs">
        <div><dt>Start value</dt><dd className="num">{usd(s.startUsd)}</dd></div>
        <div><dt>Deposits, withdrawals</dt><dd className="num">{usd(s.depositsUsd - s.withdrawalsUsd)} <span className="muted">(paper)</span></dd></div>
        <div><dt>Result</dt><dd className="num">{usd(s.pnlUsd)}</dd></div>
        <div><dt className="sub">From sales</dt><dd className="num">{usd(s.realizedUsd)}</dd></div>
        <div><dt className="sub">From dividends</dt><dd className="num">{usd(s.dividendsUsd)}</dd></div>
        <div><dt className="sub">Stocks still held</dt><dd className="num">{usd(s.heldChangeUsd)}</dd></div>
        <div><dt>End value</dt><dd className="num">{usd(s.endUsd)}</dd></div>
        <div><dt>Bought</dt><dd className="num">{usd(s.boughtUsd)}</dd></div>
        <div><dt>Sold</dt><dd className="num">{usd(s.soldUsd)}</dd></div>
        <div><dt>Costs</dt><dd className="num">{usd(s.feesUsd)}</dd></div>
        <div><dt>SPY</dt><dd className="num">{pctS(s.spyRet)}</dd></div>
        <div><dt>Same amount in SPY</dt><dd className="num">{pctS(s.sameSpyRet)}</dd></div>
      </dl>
      <p className="res-note" role={s.reconciles === false ? "status" : undefined}>
        {s.reconciles === true ? "Adds up to the ledger to the cent."
          : s.reconciles === false ? `Does not add up to the ledger: ${usd(s.diffUsd)} differs${s.breaks.length
            ? ` (the start value of ${s.breaks.map((b) => b.session).join(", ")} is not the close before)` : ""}.`
          : "Not checked."}
        {s.cashDiffUsd !== null && Math.abs(s.cashDiffUsd) >= 0.01 ? ` The cash differs from the fills by ${usd(s.cashDiffUsd)} (the paper venue's own fees and rounding).` : ""}
      </p>
      {s.corporate.length > 0 && <p className="muted res-note">Corporate actions: {s.corporate.map((c) => `${c.symbol ?? ""} ${c.type.replace(/_/g, " ")} (${c.session})`.trim()).join("; ")}.</p>}
    </>
  );
}
