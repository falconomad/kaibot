// Profiles v1 section 3.1 (F1, #1911): the four profile cards, left to right on desktop and a vertical stack on the
// phone, as one radiogroup (arrow keys move and select, one tab stop). Each card: the control meter (1-4 bars), the
// name and its promise, "You choose", the row of shields with its one text twin, and on Custom the Paper only tag.
import "./badge.css";
import { shapes } from "../components/Tiles";
import { ILL } from "./ill";
import { useRef, type CSSProperties, type KeyboardEvent } from "react";
import type { ProfileKind } from "./types";
import { KINDS } from "./types";
import { CARD, CUSTOM_NOTE, cardName, meterOf, shieldsOf } from "./cards";
export { KIND_ICON } from "./colour";

/** A tinted icon chip; its hue is the enclosing .pf-k-<kind> (or .pf-net) class's. */
export function Chip({ d, small }: { d: string; small?: boolean }) {
  const px = small ? 15 : 19;
  return <span className={small ? "pf-chip s" : "pf-chip"} aria-hidden="true"><svg width={px} height={px} viewBox="0 0 24 24"><path d={d} /></svg></span>;
}

/** Each profile's picture in its own hue (COLOURS.md 3; the shapes are ill.ts, shared with the phone app). */
export function Ill({ kind }: { kind: ProfileKind }) {
  return <svg className="pf-ill" viewBox="0 0 96 96" aria-hidden="true">{shapes(ILL[kind], (s) => (s.s ? (s.c === "w" ? "pf-ill-ws" : "pf-ill-s") : `pf-ill-${s.c}`))}</svg>;
}

function Shield({ filled, dot, i = 0 }: { filled: boolean; dot?: boolean; i?: number }) {
  return (
    <svg className={filled ? "pf-shield on" : dot ? "pf-shield dot" : "pf-shield"} width="13" height="15" viewBox="0 0 24 24" aria-hidden="true"
      style={{ "--i": i } as CSSProperties}>
      <path d="M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z" />
      {dot && <circle cx="12" cy="12" r="2.5" className="pf-shield-dot" />}
    </svg>
  );
}

export function ShieldRow({ kind }: { kind: ProfileKind }) {
  return (
    <span className="pf-shields" aria-hidden="true">
      {shieldsOf(kind).map((x, i) => <Shield key={x.key} i={i} filled={x.filled} dot={!x.filled} />)}
    </span>
  );
}

export function Meter({ n: filled }: { n: number }) {
  return <span className="pf-meter" aria-hidden="true">{[0, 1, 2, 3].map((i) => <i key={i} className={i < filled ? "on" : undefined} />)}</span>;
}

export function ProfilePicker({ selected, onSelect, unavailable, labelledBy }: {
  selected: ProfileKind;
  onSelect: (k: ProfileKind) => void;
  /** a kind that cannot be chosen yet, with the reason in words */
  unavailable: Partial<Record<ProfileKind, string>>;
  labelledBy: string;
}) {
  const refs = useRef<Partial<Record<ProfileKind, HTMLButtonElement | null>>>({});
  const open = KINDS.filter((k) => !unavailable[k]);
  const onKey = (e: KeyboardEvent, k: ProfileKind) => {
    const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    const to = step ? open[(open.indexOf(k) + step + open.length) % open.length]
      : e.key === "Home" ? open[0] : e.key === "End" ? open[open.length - 1] : null;
    if (!to) return;
    e.preventDefault();
    onSelect(to);
    refs.current[to]?.focus();
  };
  return (
    <div className="pf-pick">
      <div role="radiogroup" aria-labelledby={labelledBy} className="pf-cards">
        {KINDS.map((k) => {
          const c = CARD[k], on = k === selected, off = unavailable[k];
          return (
            <button key={k} type="button" role="radio" aria-checked={on} aria-disabled={off ? true : undefined}
              ref={(el) => { refs.current[k] = el; }} tabIndex={on ? 0 : -1} aria-label={off ? `${cardName(k)} ${off}` : cardName(k)}
              className={`pf-card pf-k-${k}${on ? " on" : ""}${off ? " off" : ""}`} onClick={() => { if (!off) onSelect(k); }} onKeyDown={(e) => onKey(e, k)}>
              {on && <span className="pf-check" aria-hidden="true"><svg width="14" height="14" viewBox="0 0 24 24"><path d="M5 12 L10 17 L19 7" /></svg></span>}
              <span className="pf-pic"><Ill kind={k} /></span>
              <Meter n={meterOf(k)} />
              <span className="pf-name">{c.title}</span>
              <span className="pf-promise">{c.promise}</span>
              <span className="pf-choose">You choose: <span className="pf-choose-v">{c.chooseLong ? <><b>{c.choose}</b> {c.chooseLong}</> : <b>{c.choose}</b>}</span></span>
              <ShieldRow kind={k} />
              <span className="pf-shield-text">{c.shields}</span>
              {k === "custom" && <><span className="pf-paper">Paper only</span>
                <span className="pf-note">{CUSTOM_NOTE}</span></>}
              {off && <span className="pf-note">{off}</span>}
            </button>
          );
        })}
      </div>
      <p className="pf-more" aria-hidden="true"><span className="pf-more-d">more you choose →</span><span className="pf-more-m">more you choose ↓</span></p>
    </div>
  );
}
