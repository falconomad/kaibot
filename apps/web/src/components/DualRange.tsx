// #1943 (M38, INTERACTIONS.md): two numbers on one line, "buys the top N, keeps until rank M". Two native range inputs, one
// above the line and one below, so the thumbs never sit on each other; each keeps its own real min and max, and both are
// placed on the same axis (`from` to `to`). Each number also has - and + buttons for one step, and arrow keys work.
import type { CSSProperties } from "react";
import "./dualrange.css";

export interface DualEnd { label: string; value: number; min: number; max: number; say: string; fewer: string; more: string; onChange: (v: number) => void }

/** Where an input spanning min..max sits on the axis from..to, for a 32 px thumb whose centre moves inside the lane. */
export function lane(min: number, max: number, from: number, to: number): { "--l": number; "--w": number } {
  const span = Math.max(1, to - from);
  return { "--l": (min - from) / span, "--w": (max - min) / span };
}

export function DualRange({ lo, hi, from, to }: { lo: DualEnd; hi: DualEnd; from: number; to: number }) {
  const at = (v: number) => (v - from) / Math.max(1, to - from);
  return (
    <div className="dual">
      <div className="dual-nums"><Num e={lo} /><Num e={hi} /></div>
      <div className="dual-lanes" data-no-drag="">
        <Lane e={lo} from={from} to={to} />
        <span className="dual-line" aria-hidden="true">
          <i className="dual-keep" style={{ transform: `scaleX(${at(hi.value)})` }} /><i className="dual-buy" style={{ transform: `scaleX(${at(lo.value)})` }} />
        </span>
        <Lane e={hi} from={from} to={to} />
      </div>
    </div>
  );
}

function Num({ e }: { e: DualEnd }) {
  return (
    <div className="dual-num" role="group" aria-label={e.label}>
      <span className="dual-label" aria-hidden="true">{e.label}</span>
      <span className="dual-ctl">
        <button type="button" aria-label={e.fewer} disabled={e.value <= e.min} onClick={() => e.onChange(e.value - 1)}>−</button>
        <output className="num" aria-live="polite">{e.value}</output>
        <button type="button" aria-label={e.more} disabled={e.value >= e.max} onClick={() => e.onChange(e.value + 1)}>+</button>
      </span>
    </div>
  );
}

function Lane({ e, from, to }: { e: DualEnd; from: number; to: number }) {
  return (
    <span className="dual-lane">
      <input type="range" min={e.min} max={e.max} step={1} value={e.value} disabled={e.min >= e.max} aria-label={e.label} aria-valuetext={e.say}
        style={lane(e.min, e.max, from, to) as CSSProperties} onChange={(x) => e.onChange(Number(x.target.value))} />
    </span>
  );
}
