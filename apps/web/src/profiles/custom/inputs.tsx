// The visual inputs of the Custom screens (#1913), kept apart from the state and the rows (controls.tsx) so Design's
// richer inputs (INTERACTIONS.md, owner 22 Dec 2026) replace them here without touching validation, payloads or gating.
// Each keeps its contract: Toggle is a role="switch" button with aria-checked; Slider is a range input and a number
// field twin sharing one label, which says the range in words when typed out of range and never clamps.
import "../../components/toggle.css";
import { useEffect, useId, useRef, useState } from "react";
import type { ProfileField } from "./contract";
import { checkTyped, label, show, stepOf } from "./model";
import { Icon, ICON } from "./icons";
import { AFFIX, NEW_KEYS } from "../builder/fields";

export function Toggle({ on, onChange, name, describedBy, disabled }: { on: boolean; onChange: (v: boolean) => void; name: string; describedBy?: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={name} aria-describedby={describedBy} className="kb-tog" disabled={disabled}
      onClick={() => onChange(!on)}>
      <span aria-hidden="true" />
    </button>
  );
}

/** A value with a slider and a number field that share one label; typing out of range says the range, never clamps. */
export function Slider({ f, value, disabled, onValue: put, onBad, labelId, error }: {
  f: ProfileField; value: number; disabled: boolean; onValue: (n: number) => void; onBad: (bad: boolean) => void; labelId: string; error?: string;
}) {
  const [text, setText] = useState(String(value));
  const [bad, setBad] = useState<string | null>(null);
  /** the value before typing began: 9 on the way to 900 is not what was meant, so a number out of range puts it back */
  const before = useRef<number | null>(null);
  /** the value that typing gave: the text stays as it was typed (1,000 on the way to 1,000,000) until she leaves the field */
  const mine = useRef<number | null>(null);
  useEffect(() => { const own = mine.current === value; mine.current = null; if (own) return; setText(String(value)); setBad(null); }, [value]);
  // a typed number out of range goes with its field: Save must never wait for a value nobody can see
  const free = useRef(onBad); free.current = onBad;
  useEffect(() => () => free.current(false), []);
  const errId = useId();
  const say = bad ?? error ?? null;
  const lo = f.min ?? 0, hi = f.max ?? 100, st = stepOf(f);
  // The -/+ buttons move one step, snapped to the step and kept in range (INTERACTIONS.md: every slider works with
  // buttons and keys too). Rounded to two places so 0.05 steps stay 0.10, not 0.15000000000000002.
  const nudge = (dir: 1 | -1) => { const n = Math.round((Math.min(hi, Math.max(lo, Math.round(value / st) * st + dir * st))) * 100) / 100; before.current = null; onBad(false); put(n); };
  const name = label(f);
  return (
    <div className="cp-slider" style={{ ["--p" as string]: `${(((value - lo) / (hi - lo || 1)) * 100).toFixed(1)}%` }}>
      <button type="button" className="cp-stp" aria-label={`${name}: less`} disabled={disabled || value <= lo} onClick={() => nudge(-1)}><Icon d={ICON.minus} /></button>
      <input type="range" className="cp-range" min={f.min ?? 0} max={f.max ?? 100} step={st} value={value} disabled={disabled} aria-labelledby={labelId}
        aria-valuetext={f.unit === "%" ? `${show(f, value)}${NEW_KEYS.has(f.key) ? "" : " of the pot"}` : `${show(f, value)} ${f.unit ?? ""}`.trim()}
        onChange={(e) => { before.current = null; onBad(false); put(Number(e.currentTarget.value)); }} />
      <button type="button" className="cp-stp" aria-label={`${name}: more`} disabled={disabled || value >= hi} onClick={() => nudge(1)}><Icon d={ICON.plus} /></button>
      <input className="cp-numf num" inputMode="decimal" value={text} disabled={disabled} aria-labelledby={labelId} onBlur={() => { before.current = null; if (!bad) setText(String(value)); }}
        aria-invalid={say ? true : undefined} aria-describedby={say ? errId : undefined}
        onChange={(e) => {
          const t = e.currentTarget.value;
          setText(t); before.current ??= value;
          const r = checkTyped(f, t);
          if ("error" in r) { setBad(r.error); onBad(true); if (value !== before.current) { mine.current = before.current; put(before.current); } } else { setBad(null); onBad(false); if (r.value !== value) mine.current = r.value; put(r.value); }
        }} />
      {(f.unit === "%" || AFFIX[f.key]?.[1]) && <span className="cp-unit" aria-hidden="true">{f.unit === "%" ? "%" : AFFIX[f.key][1].trim()}</span>}
      {say && <span id={errId} className="cp-err">{say}</span>}
    </div>
  );
}
