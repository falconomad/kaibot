// The pot as a ring (owner, 22 Dec 2026; it takes the place of colour v6's pot bar): a slice per sector in its hue, then
// cash; hairlines show the single stocks. It draws itself while the middle counts up. A slice or its chip shows only that
// sector: the slice moves out, the middle turns to it, its companies come in below, and the list follows. The geometry,
// the words and the frames are lib/ring.ts. Loaded with Portfolio (hues.css is not in the first load).
import { useMemo, type CSSProperties, type MouseEvent } from "react";
import { SECTOR_ICON } from "../lib/hues";
import { useReducedMotion } from "../lib/motion";
import { RING, type RingStock, ringCentre, ringSentence, ringSlices, shareText, sliceAt, sliceShape, useRing } from "../lib/ring";
import { HueIcon } from "./HueIcon";
import { StockBadge } from "./StockBadge";
import "./hues.css";
import "./potring.css";

const icon = (k: string) => (k === "cash" ? "bank" : SECTOR_ICON[k] ?? "layers");

export function PotRing({ stocks, cash, pot, only, onOnly }: { stocks: RingStock[]; cash: number | null; pot: number;
  only: string | null; onOnly: (sector: string | null) => void }) {
  const still = useReducedMotion();
  const key = JSON.stringify([stocks, cash, pot]);
  // the same figures are the same ring: a re-render of the page starts no motion
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const slices = useMemo(() => ringSlices(stocks, cash, pot), [key]);
  const f = useRing(slices, only, still);
  if (!slices.length) return null;
  const picked = slices.find((s) => s.key === only) ?? null, c = ringCentre(slices, only, pot);
  const pick = (k: string) => onOnly(only === k ? null : k);
  const press = (e: MouseEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect(), u = RING.size / (box.width || RING.size);
    const at = sliceAt(slices, (e.clientX - box.left) * u, (e.clientY - box.top) * u);
    if (at === "centre") onOnly(null); else if (at) pick(at);
  };
  return (
    <div className="ring">
      <div className="ring-pic">
        <svg viewBox={`0 0 ${RING.size} ${RING.size}`} role="img" aria-label={ringSentence(slices, pot)} onClick={press}>
          {f.slices.map((s) => { const g = sliceShape(s, f, slices.length === 1); return (
            <g key={s.key} className={`ring-slice hue-${s.key}${picked && picked !== slices.find((x) => x.key === s.key) ? " dim" : ""}`} transform={`translate(${g.x} ${g.y})`}>
              <path className="ring-arc" d={g.d} />{g.cuts && <path className="ring-cuts" d={g.cuts} />}</g>); })}
        </svg>
        <div key={c.key} className={`ring-mid${picked ? ` hue-${picked.key}` : ""}`} aria-hidden="true">
          {picked && <HueIcon name={icon(picked.key)} />}
          <span className="ring-title">{c.title}</span>
          <b className="num">{f.open < 1 ? `${Math.round(c.pct * f.open)}%` : shareText(c.pct)}</b>
          <span className="ring-amount num">{c.amount}</span>
        </div>
      </div>
      {picked && picked.stocks.length > 0 && (
        <div key={picked.key} className="ring-tiles" aria-hidden="true">{picked.stocks.map((s, i) => <span key={s} style={{ "--i": Math.min(i, 12) } as CSSProperties}><StockBadge symbol={s} size={40} /></span>)}</div>)}
      <div className="ring-legend" role="group" aria-label="Show one sector">
        {[...slices].sort((a, b) => Number(a.key === "cash") - Number(b.key === "cash") || b.value - a.value).map((s) => (
          <button key={s.key} type="button" className={`ring-chip hue-${s.key}`} aria-pressed={only === s.key} onClick={() => pick(s.key)}>
            <HueIcon name={icon(s.key)} />{s.name} <span className="num">{shareText(s.pct)}</span></button>))}
      </div>
    </div>
  );
}
