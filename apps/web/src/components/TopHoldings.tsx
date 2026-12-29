// Home's holdings: today's biggest moves, three rows (from components/StatusRows.tsx, which is not in the first load).
import { flushSync } from "react-dom";
import { QueryClientContext } from "@tanstack/react-query";
import { memo, useContext, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Go } from "./Signs";
import { openWhenReady, shareTile, useSharedName } from "../lib/sharedTile";
import { money, px, signedMoney } from "../lib/fmt";
import type { Freshness } from "../lib/freshness";
import { type HoldingRowData, holdLine, movers } from "../lib/holdrows";
import { FreshNote } from "./Fresh";
import { DayChange } from "./Marks";
import { StockBadge } from "./StockBadge";
import { Tick } from "./Tick";

export type { HoldingRowData } from "../lib/holdrows";

export function TopHoldings({ rows, max, top = 3, waiting = false, loading = false, from, fresh, none, more = 0, note }: { rows: HoldingRowData[]; max: number | null; top?: number;
  /** what stands in place of an empty list (lib/startover noHoldings, #1971) */ none?: { title: string; line: string };
  /** R5-APP-1: how many stocks were bought since the last close, which have no row yet, and what was traded since then */ more?: number; note?: string | null;
  /** #604: how fresh the rows' figures are (lib/freshness.ts bookFreshness); nothing shows while they are live */ fresh?: Freshness | null;
  /** The first live prices are on their way: keep the place of each book row's "today" line. */ waiting?: boolean;
  /** The book is on its way: three rows at their height, never a line that three rows then push away. */ loading?: boolean;
  /** Where the book rows' figures come from ("live" or "close"), for Tick: a change of source does not tint. */ from?: string }) {
  const moved = movers(rows, top);
  // the company names are a list of their own (lib/companies.ts), never in the first load; the line keeps its height
  const [names, setNames] = useState<((s: string) => string | null) | null | undefined>();
  useEffect(() => { let on = true; void import("../lib/companies").then((m) => { if (on) setNames(() => m.shortName); }, () => { if (on) setNames(null); }); return () => { on = false; }; }, []);
  return (
    <section aria-labelledby="hold-top-h" className="home-holdings">
      <div className="home-head"><h2 id="hold-top-h">{rows.length ? `Holding ${rows.length + more}${max ? ` of ${max}` : ""}` : none?.title ?? "Holdings"}</h2>
        <Link to="/positions">{rows.length > top ? `See all ${rows.length + more}` : "Portfolio"}<Go /></Link></div>
      {rows.length > 0 && <FreshNote f={fresh} what="Holdings" />}
      {rows.length > 0 && (moved || waiting) && <p className="muted hold-sub">{moved ? "Today's biggest moves" : "\u00a0"}</p>}
      {rows.length ? (
        <ul className="hold-rows">
          {(moved ?? rows.slice(0, top)).map((r, i) => (
            /* by place: another order puts new words in a row, it does not move the rows */
            <HoldRow key={i} r={r} name={names === undefined ? undefined : names?.(r.symbol) ?? null} waiting={waiting && !!r.book} from={from} />
          ))}
        </ul>
      ) : null}
      {rows.length ? note && <p className="muted hold-sub">{note}</p> : loading ? <span className="sk hold-wait" role="status" aria-label={none?.line} /> : none?.line ? <p className="muted" style={{ margin: 0, fontSize: "var(--t-sm)" }}>{none.line}</p> : null}
    </section>
  );
}

/** One holding row. Memoised on its data (plain values, compared as JSON): a streamed price re-renders only the rows
 *  whose figures moved, never the whole list. */
const HoldRow = memo(function HoldRow({ r, name, waiting, from }: { r: HoldingRowData; /** undefined: the names are on their way */ name: string | null | undefined; waiting: boolean; from?: string }) {
  const nav = useNavigate();
  // D7-1 (#1660): a row that opens its position page names its tile and ticker for the shared move, committed before the
  // navigation's transition takes its picture of the old page (lib/sharedTile.ts)
  const opens = r.to.startsWith("/positions/");
  const tileVt = useSharedName(r.symbol, "tile", r.key), symVt = useSharedName(r.symbol, "sym", r.key);
  const client = useContext(QueryClientContext); // none in a static render: then it simply navigates
  const open = () => {
    if (!opens || !client) { nav(r.to); return; }
    flushSync(() => shareTile(r.symbol, r.key));
    // the position's data first (at most 300 ms, the page stays meanwhile), so its header is in the transition's picture
    void openWhenReady(client, r.to.split("/")[2], () => nav(r.to));
  };
  return (
    <li>
      <button type="button" className="hold-row" onClick={open}>
        <StockBadge symbol={r.symbol} size={40} vt={tileVt} />
        <span className="hold-mid"><b style={symVt}>{r.symbol}</b>
          <span className="muted">{name === undefined ? <span className="sk sk-t" aria-hidden="true">{holdLine(r, null) || "\u00a0"}</span> : holdLine(r, name) || "\u00a0"}</span>{r.bar && <PriceBar {...r.bar} />}</span>
        <span className="hold-end num"><b><Tick value={r.value} from={from}>{money(r.value)}</Tick></b>
          {r.gain !== null && <Tick value={r.gain} from={from} className={r.gain > 0 ? "gain" : r.gain < 0 ? "loss" : "flat"}>{signedMoney(r.gain)}</Tick>}
          <DayChange pct={r.day} waiting={waiting} note={r.note} /></span>
      </button>
    </li>
  );
}, (a, b) => JSON.stringify(a) === JSON.stringify(b));

/** Where the price is between the stop and the target; the piece from the price paid to it in the result's colour. */
function PriceBar({ stop, now, target, paid }: { stop: number; now: number; target: number; paid?: number }) {
  const on = (v: number) => Math.max(0, Math.min(1, (v - stop) / (target - stop))) * 100, at = on(now), p = paid === undefined ? at : on(paid);
  return (
    <span className="pbar" role="img" aria-label={`Price ${px(now)} between stop ${px(stop)} and target ${px(target)}`}>
      <s className={at < p ? "down" : undefined} style={{ left: `${Math.min(at, p)}%`, width: `${Math.abs(at - p)}%` }} /><i style={{ left: `${at}%` }} />
    </span>
  );
}
