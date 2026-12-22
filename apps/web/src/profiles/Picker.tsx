// Profiles v1 section 3.1 (F1, #1911): the four profile cards, left to right on desktop and a vertical stack on the
// phone, as one radiogroup (arrow keys move and select, one tab stop). Each card: the control meter (1-4 bars), the
// name and its promise, "You choose", the row of shields with its one text twin, and on Custom the Paper only tag.
import "./badge.css";
import { NAME } from "../brand/brand";
import { useRef, type CSSProperties, type KeyboardEvent } from "react";
import { SHIELDS } from "../lib/safetynets";
import type { ProfileKind } from "./types";
import { KINDS } from "./types";

export interface CardWords { title: string; promise: string; choose: string; chooseLong: string; shields: string }

/** The approved words of each card (profiles_v1.md section 1, prototype Picker). */
export const CARD: Record<ProfileKind, CardWords> = {
  default: { title: `${NAME} default`, promise: `${NAME} does it all. Every safety net on.`, choose: "nothing", chooseLong: "",
    shields: `All ${SHIELDS.length} safety nets on and locked.` },
  guided: { title: "Guided", promise: `Pick how bold. ${NAME} does the rest.`, choose: "1 thing:", chooseLong: "the level",
    shields: `All ${SHIELDS.length} safety nets on and locked.` },
  flexible: { title: "Flexible", promise: "Pick how bold, and call the market yourself.", choose: "2 things:", chooseLong: "the level and the market filter",
    shields: `${SHIELDS.length - 1} locked on · market filter: yours.` },
  custom: { title: "Custom", promise: "Every dial is yours. Paper only.", choose: "everything", chooseLong: "",
    shields: "All start on. Each is yours to switch." },
};

/** Each profile's icon (COLOURS.md 3): default auto, Guided compass, Flexible sliders, Custom wrench. */
export const KIND_ICON: Record<ProfileKind, string> = {
  default: "M12 3 V6 M5 9 H19 V19 H5 Z M9 13 V14.5 M15 13 V14.5 M2.5 13 V15 M21.5 13 V15",
  guided: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M15.5 8.5 L13.5 13.5 L8.5 15.5 L10.5 10.5 Z",
  flexible: "M4 7 H12 M18 7 H20 M4 17 H6 M12 17 H20 M15 4 A3 3 0 1 0 15 10 A3 3 0 1 0 15 4 M9 14 A3 3 0 1 0 9 20 A3 3 0 1 0 9 14",
  custom: "M14.7 6.3 a1 1 0 0 0 0 1.4 l1.6 1.6 a1 1 0 0 0 1.4 0 l3.3 -3.3 a6 6 0 0 1 -7.9 7.9 l-6.2 6.2 a2.1 2.1 0 0 1 -3 -3 l6.2 -6.2 a6 6 0 0 1 7.9 -7.9 Z",
};

/** A tinted icon chip; its hue is the enclosing .pf-k-<kind> (or .pf-net) class's. */
export function Chip({ d, small }: { d: string; small?: boolean }) {
  const px = small ? 15 : 19;
  return <span className={small ? "pf-chip s" : "pf-chip"} aria-hidden="true"><svg width={px} height={px} viewBox="0 0 24 24"><path d={d} /></svg></span>;
}

/** Each profile's picture in its own hue (COLOURS.md 3, kit ill()): robot, compass, sliders, mixing desk. */
export function Ill({ kind }: { kind: ProfileKind }) {
  const body = {
    default: <><path d="M48 8v12" className="pf-ill-s" strokeWidth="5" /><circle cx="48" cy="8" r="6" className="pf-ill-w" />
      <rect x="14" y="20" width="68" height="50" rx="18" className="pf-ill-c" /><rect x="23" y="32" width="50" height="24" rx="12" className="pf-ill-k" />
      <circle cx="37" cy="44" r="5" className="pf-ill-w" /><circle cx="59" cy="44" r="5" className="pf-ill-w" />
      <rect x="4" y="36" width="7" height="18" rx="3.5" className="pf-ill-c" /><rect x="85" y="36" width="7" height="18" rx="3.5" className="pf-ill-c" />
      <path d="M26 90a22 16 0 0 1 44 0z" className="pf-ill-c" /></>,
    guided: <><circle cx="48" cy="48" r="42" className="pf-ill-c" /><circle cx="48" cy="48" r="32" className="pf-ill-k" />
      <path d="M48 20v6M48 70v6M20 48h6M70 48h6" className="pf-ill-s" strokeWidth="4" /><path d="M64 30L54 54L42 42Z" className="pf-ill-w" />
      <path d="M32 66L42 42L54 54Z" className="pf-ill-c" /></>,
    flexible: <>{([[12, 50], [41, 22], [70, 38]] as const).map(([x, y]) => <g key={x}><rect x={x} y="8" width="14" height="80" rx="7" className="pf-ill-k" />
      <rect x={x} y={y} width="14" height={88 - y} rx="7" className="pf-ill-c" /><circle cx={x + 7} cy={y + 4} r="13" className="pf-ill-w" />
      <circle cx={x + 7} cy={y + 4} r="5" className="pf-ill-c" /></g>)}</>,
    custom: <><rect x="6" y="6" width="84" height="84" rx="20" className="pf-ill-c" />
      {([[29, 29, -7, -7], [67, 29, 9, -3], [29, 67, 0, -10], [67, 67, 7, 7]] as const).map(([x, y, a, b]) => <g key={`${x}${y}`}>
        <circle cx={x} cy={y} r="15" className="pf-ill-k" /><path d={`M${x} ${y}L${x + a} ${y + b}`} className="pf-ill-ws" strokeWidth="5" /></g>)}</>,
  }[kind];
  return <svg className="pf-ill" viewBox="0 0 96 96" aria-hidden="true">{body}</svg>;
}

const n = (k: ProfileKind) => KINDS.indexOf(k) + 1;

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
  // Flexible: the market filter is the one outlined shield, drawn last (prototype)
  const order = kind === "flexible" ? [...SHIELDS.filter((s) => s.key !== "market_filter"), ...SHIELDS.filter((s) => s.key === "market_filter")] : SHIELDS;
  return (
    <span className="pf-shields" aria-hidden="true">
      {order.map((s, i) => kind === "custom" ? <Shield key={s.key} i={i} filled={false} dot />
        : <Shield key={s.key} i={i} filled={!(kind === "flexible" && s.key === "market_filter")} />)}
    </span>
  );
}

export function Meter({ n: filled }: { n: number }) {
  return <span className="pf-meter" aria-hidden="true">{[0, 1, 2, 3].map((i) => <i key={i} className={i < filled ? "on" : undefined} />)}</span>;
}

/** "Guided. Pick how bold. You choose 1 thing: the level. All 12 safety nets on and locked." */
export const cardName = (k: ProfileKind) => {
  const c = CARD[k];
  return `${c.title}. ${c.promise} You choose ${c.choose}${c.chooseLong ? ` ${c.chooseLong}` : ""}. ${c.shields}`;
};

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
              <Meter n={n(k)} />
              <span className="pf-name">{c.title}</span>
              <span className="pf-promise">{c.promise}</span>
              <span className="pf-choose">You choose: <span className="pf-choose-v">{c.chooseLong ? <><b>{c.choose}</b> {c.chooseLong}</> : <b>{c.choose}</b>}</span></span>
              <ShieldRow kind={k} />
              <span className="pf-shield-text">{c.shields}</span>
              {k === "custom" && <><span className="pf-paper">Paper only</span>
                <span className="pf-note">Results are labelled Custom paper run: not tested.</span></>}
              {off && <span className="pf-note">{off}</span>}
            </button>
          );
        })}
      </div>
      <p className="pf-more" aria-hidden="true"><span className="pf-more-d">more you choose →</span><span className="pf-more-m">more you choose ↓</span></p>
    </div>
  );
}
