// "Upcoming earnings" on Home (lib/earnings.ts, migration 0054): the held stocks' next reports within 30 days. One calm
// card: symbol, date, days until, before/after market when the calendar says, the estimated EPS. Display only: no
// link, no order, never a warning colour. Lazy (pages/Home.tsx, through components/Lines.tsx): not in the first load.
//
// Third audit, W-6: the card never says "no earnings reports" from an empty answer. Under the list it says what the
// calendar knows (a held stock whose next report is later than the 30 days) and, apart from that, which held stocks the
// calendar gave no date for (lib/earnings.ts coverage). `held` comes from the book Home has already loaded.
// #1224: the footer names the sources of the rows (Alpha Vantage, and Finnhub for the held stocks Alpha Vantage lacks);
// when the list mixes them, a Finnhub row says so in its small line.
import { useQuery } from "@tanstack/react-query";
import { MIN, poll } from "../lib/poll";
import { HELD_UNKNOWN_TEXT, NOTHING_HELD_TEXT, NOT_LOADED_TEXT, TIME_LABEL, type Upcoming, clearText, coverage, dateText, estimateText,
  fetchUpcoming, missingText, rowSourceText, sourceText, staleText, untilText } from "../lib/earnings";
import { useHold } from "./Reserve";
import "./earnings.css";

/** Nothing while loading, before migration 0054 or on an error (the card is extra, never a reason for an error row).
 *  Polls every 30 minutes while the tab is visible: the calendar changes once a day.
 *  `held`: the symbols of the stocks held (the book's positions); undefined while the page has not read them. */
export default function UpcomingEarnings({ held }: { held?: readonly string[] | null }) {
  const q = useQuery({ queryKey: ["upcoming-earnings"], queryFn: fetchUpcoming, staleTime: 10 * MIN, retry: 1, ...poll(30 * MIN) });
  useHold(q.isLoading);
  // #1332 a (audit 5): on Home the card shows only when it has a date to report; with none it takes no space
  if (!q.data || !hasDates(q.data, held)) return null;
  return <EarningsCard data={q.data} held={held} />;
}

/** #1332 a: a held stock reports inside the window (the card's list is not empty). */
export const hasDates = (data: Upcoming, held?: readonly string[] | null) => data.fetchedAt !== null && coverage(data, held).soon.length > 0;

export function EarningsCard({ data, held, now = Date.now() }: { data: Upcoming; held?: readonly string[] | null; now?: number }) {
  const stale = staleText(data.fetchedAt, now);
  const c = coverage(data, held);
  // what the card may say when it lists nothing, and what it must add when the calendar lacks a held stock
  const loaded = data.fetchedAt !== null;
  const clear = loaded ? clearText(c) : null;
  const missing = loaded ? missingText(c) : null;
  const none = !loaded ? NOT_LOADED_TEXT : c.soon.length || clear || missing ? null : !c.held ? HELD_UNKNOWN_TEXT : NOTHING_HELD_TEXT;
  return (
    <section className="er" aria-labelledby="er-h">
      <h2 id="er-h" className="er-h">Upcoming earnings</h2>
      {loaded && c.soon.length > 0 && (
        <ul className="er-list">
          {c.soon.map((r) => {
            const est = estimateText(r);
            const from = rowSourceText(r, c.soon);
            return (
              <li key={`${r.symbol}-${r.reportDate}`} className="er-row">
                <span className="er-sym num">{r.symbol}</span>
                <span className="er-when">
                  <span className="er-date">{dateText(r.reportDate)}</span>
                  <span className="er-sub">{untilText(r.daysUntil)}{r.time ? ` · ${TIME_LABEL[r.time]}` : ""}{from ? ` · ${from}` : ""}</span>
                </span>
                {est && <span className="er-est num">{est}</span>}
              </li>
            );
          })}
        </ul>
      )}
      {none && <p className="er-empty">{none}</p>}
      {clear && <p className="er-empty" data-er="clear">{clear}</p>}
      {missing && <p className="er-empty" data-er="missing">{missing}</p>}
      <p className="er-src">{sourceText(data.items)}{stale ? <span className="er-stale"> · {stale}</span> : null}</p>
    </section>
  );
}
