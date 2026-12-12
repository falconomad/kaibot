// #1331 (charts_v1 section 3): horizontal bars with a cap line. The figure is printed first (never depends on the bar),
// the fill is neutral (--control: a weight is neither gain nor loss), the cap is one labelled --slate line, and a bar
// at 90% of the cap or more says "near the cap" in words as well as colour. Scale 0 to `max` (50%: the 40% line sits at
// 80% of the width), so every bar is comparable. A table stands behind it ("Show table").
import { useState, type ReactNode } from "react";
import { nearCap } from "../lib/sectors";
import "./bars.css";

export interface BarRow { key: string; label: string; pct: number; note?: string }
const p1 = (v: number) => `${v.toFixed(1)}%`;

export function Bars({ rows, cap, max = 50, label, table }: { rows: BarRow[]; cap: number | null; max?: number; label: string;
  /** the table behind the bars: headers and rows */ table: { head: string[]; rows: ReactNode[][] } }) {
  const [asTable, setAsTable] = useState(false);
  const w = (v: number) => `${Math.max(0, Math.min(100, (v / max) * 100))}%`;
  return (
    <div className="bars">
      <button type="button" className="linkish bars-tbtn" onClick={() => setAsTable(!asTable)}>{asTable ? "Show bars" : "Show table"}</button>
      {asTable ? (
        <table className="list" tabIndex={0} aria-label={label}>
          <thead><tr>{table.head.map((h, i) => <th key={h} className={i ? "r" : undefined}>{h}</th>)}</tr></thead>
          <tbody>{table.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? "r num" : undefined}>{c}</td>)}</tr>)}</tbody>
        </table>
      ) : (
        <ul className="bars-list" aria-label={label}>
          {rows.map((r) => {
            const near = cap !== null && nearCap(r.pct, cap);
            return (
              <li key={r.key} className="bars-row">
                <span className="bars-name">{r.label}</span>
                <span className={`bars-fig num${near ? " bars-near" : ""}`}>{p1(r.pct)}{near ? " · near the cap" : ""}{r.note ? ` ${r.note}` : ""}</span>
                <span className="bars-track" aria-hidden="true">
                  <i className="bars-fill" style={{ width: w(r.pct) }} />
                  {cap !== null && <i className="bars-cap" style={{ left: w(cap) }} />}
                </span>
              </li>
            );
          })}
          {cap !== null && <li className="bars-caplabel" aria-hidden="true"><span /><span /><span className="bars-track"><span style={{ left: w(cap) }}>{cap}% cap</span></span></li>}
        </ul>
      )}
    </div>
  );
}
