// The pot as a ring (owner, 22 Dec 2026; it takes the place of colour v6's pot bar): a slice per sector in its hue, then
// cash, each a thick piece with round corners and a soft gradient. It draws itself while the middle counts up. A slice or its chip shows only that
// sector: the slice grows, the middle turns to it, its companies come in below, and the list follows. The geometry,
// the words and the frames are lib/ring.ts. Loaded with Portfolio (hues.css is not in the first load).
import { useId, useMemo, type CSSProperties, type MouseEvent } from "react";
import { SECTOR_ICON } from "../lib/hues";
import { useReducedMotion } from "../lib/motion";
import { RING, RING_COLOURS, type RingStock, ringCentre, ringSentence, ringSlices, shareText, sliceAt, sliceShape, useRing } from "../lib/ring";
import { HueIcon } from "./HueIcon";
import { StockBadge } from "./StockBadge";
import "./potring.css";

const icon = (k: string) => (k === "cash" ? "wallet" : SECTOR_ICON[k] ?? "layers");
/** A slice's colour in both themes; potring.css takes the one of the theme on screen. */
const paint = (k: string) => ({ "--rd": RING_COLOURS[k][0], "--rl": RING_COLOURS[k][1] }) as CSSProperties;
const tint = (share: number, to: string) => ({ stopColor: `color-mix(in srgb, var(--r) ${Math.round((1 - share) * 100)}%, ${to})` });

export function PotRing({ stocks, cash, pot, limit = null, note = null, only, onOnly }: { stocks: RingStock[]; cash: number | null; pot: number; /** the level's sector limit, in percent */ limit?: number | null; /** the limits in words, under the chips */ note?: { text: string; near: boolean } | null;
  only: string | null; onOnly: (sector: string | null) => void }) {
  const still = useReducedMotion(), id = useId();
  const key = JSON.stringify([stocks, cash, pot]);
  // the same figures are the same ring: a re-render of the page starts no motion
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const slices = useMemo(() => ringSlices(stocks, cash, pot), [key]);
  const f = useRing(slices, only, still);
  if (!slices.length) return null;
  const picked = slices.find((s) => s.key === only) ?? null, c = ringCentre(slices, only, pot, limit);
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
          {f.slices.map((s) => { const g = sliceShape(s, f, slices.length === 1), k = s.key === "cash" ? 1 : 0; return (
            <g key={s.key} className={`ring-slice ring-hue${picked && picked.key !== s.key ? " dim" : ""}`} style={paint(s.key)} transform={g.x || g.y ? `translate(${g.x} ${g.y})` : undefined}>
              <radialGradient id={`${id}${s.key}`} gradientUnits="userSpaceOnUse" cx={RING.c} cy={RING.c} r={RING.outer}>
                <stop offset={RING.inner / RING.outer} style={tint(RING.shade[k], "black")} /><stop offset="1" style={tint(RING.light[k], "white")} /></radialGradient>
              <path className="ring-arc" d={g.d} fill={`url(#${id}${s.key})`} /></g>); })}
        </svg>
        <div key={c.key} className="ring-mid ring-hue" style={paint(picked?.key ?? "other")} aria-hidden="true">
          {picked && <HueIcon name={icon(picked.key)} />}
          <span className="ring-title">{c.title}</span>
          <b className="num">{f.open < 1 ? `${Math.round(c.pct * f.open)}%` : shareText(c.pct)}</b>
          <span className="ring-amount num">{c.amount}</span>
          {c.limit && <span className={`ring-amount num${c.near ? " near" : ""}`}>{c.limit}</span>}
        </div>
      </div>
      {picked && picked.stocks.length > 0 && (
        <div key={picked.key} className="ring-tiles" aria-hidden="true">{picked.stocks.map((s, i) => <span key={s} style={{ "--i": Math.min(i, 12) } as CSSProperties}><StockBadge symbol={s} size={40} /></span>)}</div>)}
      <div className="ring-legend" role="group" aria-label="Show one sector">
        {[...slices].sort((a, b) => Number(a.key === "cash") - Number(b.key === "cash") || b.value - a.value).map((s) => (
          <button key={s.key} type="button" className="ring-chip ring-hue" style={paint(s.key)} aria-pressed={only === s.key} onClick={() => pick(s.key)}>
            <HueIcon name={icon(s.key)} />{s.name} <span className="num">{shareText(s.pct)}</span></button>))}
      </div>
      {note && <p className={`ring-note num${note.near ? " near" : ""}`}>{note.text}</p>}
    </div>
  );
}
