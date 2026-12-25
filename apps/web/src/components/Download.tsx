// #1290 (audit 4 P-7): Results, block 7 "Download" (docs/design/results_page.md): the month's statement, which must
// add up to the ledger (start + deposits - withdrawals + result = end, kb_statement's check), and three CSV files:
// the statement, its fills and the pot by day. Shown for every run with a ledger (also a past run: section 4).
// The dashboard is the owner's only (main.tsx); kb_statement is owner-only in the database too (migration 0078).
import { useState } from "react";
import type { Run } from "../lib/api";
import type { SeriesPoint } from "../lib/book";
import { type Statement, download, monthWord, parseStatement } from "../lib/statement";
import { runOver } from "../lib/useResults";
import { DOWNLOAD_WORDS, monthSoFar, statementFiles, statementMonths, statementView, useStatement } from "../lib/useStatement";
import { ErrorState } from "./States";
import { ListCard, ListRow, SectionHead } from "./Cards";
import { Sheet } from "./Sheet";
import { TONE_ICON } from "./Tone";

/** The three files of the month in hand; one that has nothing in it yet cannot be pressed. */
function Files({ run, series, s }: { run: Run; series: SeriesPoint[] | undefined; s: Statement | null }) {
  return (
    <div className="res-dl-btns">
      {statementFiles(run, series, s).map((f) => <button key={f.key} type="button" disabled={!f.body} onClick={() => f.body && download(f.name, f.body())}>{f.label}</button>)}
    </div>
  );
}

/** Results' last list: the month's statement and the newest month's files, each in its sheet (they share one query). */
export function DownloadCard({ run, series }: { run: Run; series: SeriesPoint[] | undefined }) {
  const [open, setOpen] = useState<"statement" | "files" | null>(null), [last, setLast] = useState(open);
  const show = (k: "statement" | "files") => { setLast(k); setOpen(k); };
  const q = useStatement(run, null), s = parseStatement(q.data);
  return (
    <section className="res-dl" aria-labelledby="dlc-h">
      <SectionHead id="dlc-h" count={s ? monthSoFar(s, runOver(run)) : undefined}>Download</SectionHead>
      <ListCard>
        <ListRow icon={TONE_ICON.doc} tone="blue" title={DOWNLOAD_WORDS.open} sub={DOWNLOAD_WORDS.openSub} onPress={() => show("statement")} />
        <ListRow icon={TONE_ICON.download} tone="cyan" title={DOWNLOAD_WORDS.files} sub={DOWNLOAD_WORDS.filesSub} onPress={() => show("files")} />
      </ListCard>
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={last === "files" ? DOWNLOAD_WORDS.files : DOWNLOAD_WORDS.sheet}>
        {last === "statement" && <DownloadBlock run={run} series={series} />}
        {last === "files" && <>{q.isError && <ErrorState compact what="The statement" error={q.error} retry={() => q.refetch()} />}<Files run={run} series={series} s={s} /></>}
      </Sheet>
    </section>
  );
}

export function DownloadBlock({ run, series }: { run: Run; series: SeriesPoint[] | undefined }) {
  const [month, setMonth] = useState<string | null>(null);
  const q = useStatement(run, month);
  const s = parseStatement(q.data);
  return (
    <section aria-label={DOWNLOAD_WORDS.sheet}>
      {q.isError && <ErrorState compact what="The statement" error={q.error} retry={() => q.refetch()} />}
      {q.isPending && <span className="sk sk-line" role="status" aria-label="Loading" />}
      {!q.isPending && !q.isError && !s && <p className="muted res-note">{DOWNLOAD_WORDS.none}</p>}
      {s && (<>
        <label className="res-dl-month">Month{" "}
          <select value={s.month} onChange={(e) => setMonth(e.target.value)}>
            {statementMonths(s).map((m) => <option key={m} value={m}>{monthWord(m)}</option>)}
          </select>
        </label>
        <StatementView s={s} over={runOver(run)} />
      </>)}
      <Files run={run} series={series} s={s} />
    </section>
  );
}

export function StatementView({ s, over }: { s: Statement; over?: boolean }) {
  const v = statementView(s, over);
  if (v.empty !== null) return <p className="muted res-note">{v.empty}</p>;
  return (
    <>
      <p className="muted res-note">{v.head}</p>
      <dl className="res-dl-figs">
        {v.rows.map((r) => <div key={r.k}><dt className={r.sub ? "sub" : undefined}>{r.k}</dt><dd className="num">{r.v}{r.note && <> <span className="muted">{r.note}</span></>}</dd></div>)}
      </dl>
      <p className="res-note" role={v.off ? "status" : undefined}>{v.check}</p>
      {v.corporate && <p className="muted res-note">{v.corporate}</p>}
    </>
  );
}
