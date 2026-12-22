// #1331 (charts_v1 section 3): Positions' sector weights against the level's sector cap, and the largest stock against
// the per-stock cap. Phones: one closed row that opens to the bars (owner's choice 3A); tablet and desktop: open.
// Caps: lib/model BOOK_LEVELS (the tested mirror of config/profiles.yaml, W4-05) until the level's limits come as data
// (#1349 H2).
import type { Book } from "../lib/book";
import type { Level } from "../lib/api";
import { money } from "../lib/fmt";
import { sectorView } from "../lib/portfolioview";
import { Accordion } from "./Accordion";
import { Bars } from "./Bars";

export function SectorWeights({ book, level }: { book: Book; level: Level | null }) {
  const v = sectorView(book, level);
  if (!v) return null;
  if (v.none) return <p className="muted sector-none">{v.none}</p>;
  const { w, cap, head, summary } = v;
  const body = (
    <>
      <Bars label="Share of the pot by sector" cap={cap}
        rows={w.sectors.map((s) => ({ key: s.name, label: s.name, pct: s.pct }))}
        table={{ head: ["Sector", "Share of pot", "Value", "Stocks"], rows: w.sectors.map((s) => [s.name, `${s.pct.toFixed(1)}%`, money(s.value), String(s.stocks)]) }} />
      {v.cash && <p className="muted sector-cash num">{v.cash}</p>}
      {w.largest && (
        <Bars label="Largest stock against the per-stock cap" cap={v.nameCap}
          rows={[{ key: w.largest.symbol, label: `Largest stock ${w.largest.symbol}`, pct: w.largest.pct }]}
          table={{ head: ["Stock", "Share of pot"], rows: [[w.largest.symbol, `${w.largest.pct.toFixed(1)}%`]] }} />
      )}
    </>
  );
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
