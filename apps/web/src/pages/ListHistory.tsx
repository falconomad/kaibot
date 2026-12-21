// #1015: price history for backtesting, under a saved custom list. After a save that brings tickers with no history,
// it asks "Download 10 years of history for backtesting?" (Yes / Not now); Yes queues them for the Mac's night job
// (kb_request_history). Each new ticker then shows its status: queued, downloading, ready, or failed with the reason.
// Catalogue stocks are downloaded every night with the index and are not listed. Server text is rendered as plain text.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { MIN, poll } from "../lib/poll";
import { NO_DB, QUESTION, WHEN, historyWords, toAsk, waiting, type HistoryItem } from "../lib/history";
import { listWords, rpcErrorText } from "../lib/tickers";
import { NAME } from "../brand/brand";

export const historyKey = (symbols: string[]) => ["history", [...symbols].sort().join(",")];

/** `symbols`: the saved list's tickers outside the catalogue. `asked`: the tickers of the save that just happened
 *  (the question is put once per save; null when the list was only opened). */
export function ListHistory(p: { symbols: string[]; asked: { at: number; symbols: string[] } | null }) {
  return p.symbols.length ? <HistoryPanel {...p} /> : null;
}

function HistoryPanel({ symbols, asked }: { symbols: string[]; asked: { at: number; symbols: string[] } | null }) {
  const qc = useQueryClient();
  const key = historyKey(symbols);
  // while a ticker waits for the night job, its status is asked again every minute (visible tab only, lib/poll)
  const open = waiting(qc.getQueryData<HistoryItem[] | null>(key) ?? []);
  const q = useQuery({ queryKey: key, queryFn: () => api.historyStatus(symbols), staleTime: 30_000, refetchOnWindowFocus: false, retry: false,
    ...poll(open ? MIN : false) });
  const [answered, setAnswered] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [later, setLater] = useState(false);

  if (q.isPending) return <span className="muted" role="status" aria-busy="true" style={{ fontSize: "var(--t-sm)" }}>Checking the price history…</span>;
  if (q.isError) return <span className="loss" role="alert" style={{ fontSize: "var(--t-sm)" }}>Couldn't read the price history: {rpcErrorText(q.error)}</span>;
  if (q.data === null) return <span className="muted" style={{ fontSize: "var(--t-sm)" }}>{NO_DB}</span>;
  const items = q.data ?? [];
  const none = toAsk(items);
  const fromSave = asked && answered !== asked.at ? none.filter((s) => asked.symbols.includes(s)) : [];
  const offer = fromSave.length ? fromSave : later ? none : [];

  async function request(syms: string[]) {
    setBusy(true); setErr(null);
    try {
      const got = await api.requestHistory(syms);
      const by = new Map(got.map((i) => [i.symbol, i]));
      qc.setQueryData<HistoryItem[] | null>(key, (old) => (old ?? []).map((i) => by.get(i.symbol) ?? i));
      if (asked) setAnswered(asked.at);
      setLater(false);
    } catch (e) { setErr(rpcErrorText(e)); } finally { setBusy(false); }
  }

  return (
    <section aria-labelledby="ml-hist-h" className="kb-ml-hist" style={{ display: "flex", flexDirection: "column", gap: "var(--sp-2)" }}>
      <h4 id="ml-hist-h" className="kb-ml-label" style={{ margin: 0 }}>Price history for backtesting</h4>
      {offer.length > 0 && (
        <div role="group" aria-labelledby="ml-hist-q" className="kb-ml-warn swap" style={{ flexDirection: "column", alignItems: "flex-start", gap: "var(--sp-2)" }}>
          <b id="ml-hist-q">{QUESTION}</b>
          <span className="muted" style={{ fontSize: "var(--t-sm)" }}>{listWords(offer)} {offer.length === 1 ? "has" : "have"} no price history in {NAME} yet. {WHEN}</span>
          <span className="kb-row" style={{ gap: "var(--sp-2)" }}>
            <button type="button" className="primary" disabled={busy} onClick={() => void request(offer)}>{busy ? "Asking…" : "Yes"}</button>
            <button type="button" disabled={busy} onClick={() => { if (asked) setAnswered(asked.at); setLater(false); }}>Not now</button>
          </span>
        </div>
      )}
      {err && <span className="loss" role="alert" style={{ fontSize: "var(--t-sm)" }}>{err}</span>}
      <ul aria-label="History status of each ticker" style={{ margin: 0, paddingLeft: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: "var(--sp-1)", fontSize: "var(--t-sm)" }}>
        {items.filter((i) => !i.inIndex).map((i) => {
          const w = historyWords(i);
          return (
            <li key={i.symbol} data-status={i.status} aria-label={`${i.symbol}: ${w.label}${w.detail ? `, ${w.detail}` : ""}`}>
              <b className="num">{i.symbol}</b>{" "}
              <span className={i.status === "failed" ? "loss" : i.status === "ready" ? undefined : "muted"}>{w.label}</span>
              {w.detail && <span className="muted"> · {w.detail}</span>}
              {i.status === "failed" && <> <button type="button" className="linkbtn" style={{ fontSize: "var(--t-cap)" }} disabled={busy}
                aria-label={`Ask again for the history of ${i.symbol}`} onClick={() => void request([i.symbol])}>Ask again</button></>}
            </li>
          );
        })}
      </ul>
      {!offer.length && none.length > 0 && (
        <button type="button" className="linkbtn" style={{ fontSize: "var(--t-sm)", alignSelf: "flex-start" }} onClick={() => setLater(true)}>
          Download history for {listWords(none)}
        </button>
      )}
    </section>
  );
}
