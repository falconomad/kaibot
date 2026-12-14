// #1331 (charts_v1 section 3): Positions' sector weights against the level's sector cap, and the largest stock against
// the per-stock cap. Phones: one closed row that opens to the bars (owner's choice 3A); tablet and desktop: open.
// Caps: lib/model BOOK_LEVELS (the tested mirror of config/profiles.yaml, W4-05) until the level's limits come as data
// (#1349 H2).
import type { Book } from "../lib/book";
import type { Level } from "../lib/api";
import { BOOK_LEVELS } from "../lib/model";
import { money } from "../lib/fmt";
import { sectorWeights } from "../lib/sectors";
import { Accordion } from "./Accordion";
import { Bars } from "./Bars";

export function SectorWeights({ book, level }: { book: Book; level: Level | null }) {
  const w = sectorWeights(book);
  if (!w) return null;
  const lim = level ? BOOK_LEVELS[level] : null;
  const cap = lim?.sectorPct ?? null;
  const top = w.sectors[0];
  if (!top) return <p className="muted sector-none">Nothing held: all cash.</p>;
  const pct = (v: number) => `${Math.round(v)}%`;
  const head = cap !== null && w.sectors.every((s) => s.pct <= cap) ? `no sector above ${cap}% of the pot` : cap !== null ? `a sector above ${cap}%` : "";
  const body = (
    <>
      <Bars label="Share of the pot by sector" cap={cap}
        rows={w.sectors.map((s) => ({ key: s.name, label: s.name, pct: s.pct }))}
        table={{ head: ["Sector", "Share of pot", "Value", "Stocks"], rows: w.sectors.map((s) => [s.name, `${s.pct.toFixed(1)}%`, money(s.value), String(s.stocks)]) }} />
      {w.cashPct !== null && <p className="muted sector-cash num">Cash {w.cashPct.toFixed(1)}% (not a sector)</p>}
      {w.largest && (
        <Bars label="Largest stock against the per-stock cap" cap={lim?.namePct ?? null}
          rows={[{ key: w.largest.symbol, label: `Largest stock ${w.largest.symbol}`, pct: w.largest.pct }]}
          table={{ head: ["Stock", "Share of pot"], rows: [[w.largest.symbol, `${w.largest.pct.toFixed(1)}%`]] }} />
      )}
    </>
  );
  const summary = `largest ${top.name} ${pct(top.pct)}${cap !== null ? ` of ${cap}%` : ""}`;
  return (
    <>
      <div className="phone-only sector-fold"><Accordion title="By sector" hint={summary}>{body}</Accordion></div>
      <section className="card desk-only sector-card" aria-labelledby="sec-h">
        <div className="sector-head"><h2 id="sec-h">By sector</h2><span className="muted">{head}</span></div>
        {body}
      </section>
    </>
  );
}
