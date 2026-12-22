// Stock summary card (display-only AI; /api/summary and migration 0023): what the company is, its latest news,
// the next earnings date and any announced corporate action, in plain words, with who wrote it and from what.
// Shown in the stock sheets (Positions), on the trade page and behind an accepted chip in My lists. The first view of
// a stock on a day writes that day's card; later views read it. Nothing here changes a trade. With no card (none
// yet, summaries unavailable on this deployment, or 0023 not applied) it says there is none yet.
import "./stocksummary.css";
import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { api } from "../lib/api";
import { day } from "../lib/fmt";
import { actionsLine, creditLine, earningsLine, newsNote } from "../lib/summary";
import { NAME } from "../brand/brand";

/** `hideEmpty` (S7-20, #1656): the stock sheets leave the block out when there is no card (none yet, or summaries
 *  switched off on this deployment): an empty card at the end of the sheet said only that there was nothing. Where the
 *  summary is the whole sheet (My lists) the sentence stays. */
export function StockSummary({ symbol, hideEmpty = false, level: H = "h3" }: { symbol: string; hideEmpty?: boolean; /** the heading's level: h2 on a page, h3 in a sheet */ level?: "h2" | "h3" }) {
  const id = useId();
  const q = useQuery({ queryKey: ["stockSummary", symbol], queryFn: () => api.stockSummary(symbol), staleTime: 30 * 60_000,
    refetchOnWindowFocus: false, retry: false });
  const s = q.data;
  if (hideEmpty && q.isSuccess && !s) return null;
  // What a screen reader is told as the card changes (#327): one short, polite line. The card's own text is read in
  // place; the skeleton is decoration.
  const said = q.isPending ? `Loading the summary for ${symbol}` : q.isError ? `The summary for ${symbol} couldn't load.`
    : !s ? `No summary for ${symbol} yet.` : `The summary for ${symbol} is shown.`;
  return (
    <section className="ss" aria-labelledby={id} aria-busy={q.isPending}>
      <H id={id} className="ss-h">In plain words</H>
      <span className="sr-only" role="status">{said}</span>
      {q.isPending ? (
        <div className="ss-sk" aria-hidden="true">
          <span className="sk" style={{ height: 15, borderRadius: "var(--r-tag)" }} /><span className="sk" style={{ height: 15, width: "70%", borderRadius: "var(--r-tag)" }} />
        </div>
      ) : q.isError ? (
        <p className="ss-meta">Couldn't load the summary. The rest of this page is unaffected.</p>
      ) : !s ? (
        <p className="ss-body muted">No summary for {symbol} yet. {NAME} writes one the first time a stock is opened on a trading day, when summaries are switched on.</p>
      ) : (
        <>
          {s.about && <p className="ss-body">{s.about}</p>}
          {s.news.length > 0 ? (
            <ul className="ss-news" aria-label="Latest news">
              {s.news.map((n, i) => <li key={i}><span className="ss-body">{n.text}</span><span className="ss-meta">{n.source ? `${n.source} · ` : ""}{day(n.date)}</span></li>)}
            </ul>
          ) : <p className="ss-body muted">{newsNote(s)}</p>}
          <p className="ss-body">{earningsLine(s)}</p>
          <p className="ss-body">{actionsLine(s)}</p>
          <p className="ss-meta">{creditLine(s)}</p>
        </>
      )}
    </section>
  );
}
