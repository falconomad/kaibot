// B7-2 (#1619), the web half: "What it would pick today", loaded on demand by the builder. Stocks only, from the last
// close: symbols, names and ranks, never a return, a past result or anything about the future (owner, 17 Dec 2026).
// It asks kb_rule_preview with the five fields (no name, no reason) a moment after the last change, uses no test and
// logs no trial. Until the function is in the database it says it is not switched on yet.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { StockBadge } from "./StockBadge";
import { rulesRpc } from "../lib/rulesRpc";
import { PREVIEW_ABOUT, PREVIEW_OFF, filterLine, previewError, previewFrom, previewRule, type Preview } from "../lib/rulePreview";
import type { RuleFields } from "../lib/rules";
import { dateWord } from "../lib/fmt";

const SHOWN = 10;

function useSettled<T>(v: T, ms: number): T {
  const [x, setX] = useState(v);
  useEffect(() => { const t = setTimeout(() => setX(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return x;
}

function usePreview(fields: RuleFields) {
  const wire = previewRule(fields);
  const key = useSettled(wire ? JSON.stringify(wire) : null, 600);
  const q = useQuery({
    queryKey: ["rulePreview", key],
    enabled: key !== null,
    staleTime: 5 * 60_000,
    retry: false,
    queryFn: async (): Promise<Preview> => {
      try { return previewFrom(await rulesRpc.preview(JSON.parse(key!) as Record<string, unknown>)); } catch (e) { return previewError(e); }
    },
  });
  return { wire, q };
}

/** #1943, step 2 on a phone: the first eight of the same real order, as tiles (the same question, asked once: one query key).
 *  Nothing is drawn while there is no real order to show: never a made-up one. */
export function RankStrip({ fields }: { fields: RuleFields }) {
  const { wire, q } = usePreview(fields);
  const p = q.data;
  if (wire === null || p?.kind !== "ok" || !p.picks.length) return null;
  const top = p.picks.slice(0, 8);
  return (
    <section className="rb-strip" aria-labelledby="rs-h" aria-busy={q.isFetching}>
      <p className="rb-strip-h"><b id="rs-h">How it lines them up</b><span className="muted num">{p.asOf ? dateWord(p.asOf) : "last close"}</span></p>
      <ol>{top.map((x) => <li key={x.symbol}><StockBadge symbol={x.symbol} size={32} whole /><b className="num">{x.symbol}</b><span className="muted num">{x.rank}</span></li>)}</ol>
      <p className="muted rules-note" role="status">Best first: {top.slice(0, 3).map((x) => x.symbol).join(", ")}. Names only, no returns.</p>
    </section>
  );
}

export default function RulePreview({ fields }: { fields: RuleFields }) {
  const { wire, q } = usePreview(fields);
  const [all, setAll] = useState(false);
  const p = q.data;
  return (
    <section className="card rules-preview" aria-labelledby="pv-h" aria-busy={q.isFetching}>
      <h2 id="pv-h">What it would pick today</h2>
      {wire === null ? <p className="muted rules-note">Choose what the rule looks for{fields.universe === "list" ? " and a list" : ""} to see the stocks it would pick.</p>
        : !p ? <span className="sk sk-card rules-preview-sk" role="status" aria-label="Loading the picks" />
        : p.kind === "off" ? <p className="muted rules-note">{PREVIEW_OFF}</p>
        : p.kind === "error" ? <p className="rules-note" role="alert">Couldn't get the picks: {p.text}.{" "}
            <button type="button" className="linkbtn" onClick={() => { void q.refetch(); }}>Try again</button></p>
        : !p.picks.length ? <p className="muted rules-note">{p.note ?? "It would pick no stock today."}</p>
        : <>
          <p className="muted rules-note rules-preview-head num">
            {p.asOf ? `From the close of ${dateWord(p.asOf)}` : "From the last close"} · {p.picks.length} stock{p.picks.length === 1 ? "" : "s"}
            {p.universeSize ? ` of ${p.universeSize}` : ""}{q.isFetching ? " · updating…" : ""}</p>
          <ol className="rules-picks" aria-label="Stocks it would pick today">
            {(all ? p.picks : p.picks.slice(0, SHOWN)).map((x) => (
              <li key={x.symbol}><span className="num rules-pick-rank" aria-label={`rank ${x.rank}`}>{x.rank}</span>
                <StockBadge symbol={x.symbol} size={28} /><b className="num">{x.symbol}</b>{x.name && <span className="muted rules-pick-name">{x.name}</span>}</li>
            ))}
          </ol>
          {p.picks.length > SHOWN && <button type="button" className="linkbtn" aria-expanded={all} onClick={() => setAll((v) => !v)}>
            {all ? "Show fewer" : `Show all ${p.picks.length}`}</button>}
          {p.filterToday && <p className="rules-note">{filterLine(p.filterToday)}</p>}
          {p.note && <p className="muted rules-note">{p.note}</p>}
        </>}
      <p className="muted rules-note rules-preview-about">{PREVIEW_ABOUT}</p>
    </section>
  );
}
