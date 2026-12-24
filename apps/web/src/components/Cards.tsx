// The plain cards of the clean-up (owner, 22 Dec 2026; values: cleanup.md 1): one list card with rows, a section's head,
// the status card with its ring, three facts under a hairline, one card for "nothing here", an error or loading. The colour
// lives in the small icon squares and the state words. The phone app has the same parts under the same names
// (apps/mobile/src/ui/Cards.tsx). Loaded with the pages that use them, never first.
import "./tiles.css";
import "./cards.css";
import { useId, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { CARD_ICON, STATE_MARK, type CardIcon, type StateTone } from "../lib/cardicons";
import { TILE_ICON, type TileIcon, type Tone } from "./Tiles";

/** An icon's name in either set, or any path on a 24 box. */
type IconD = TileIcon | CardIcon | (string & {});
const ICONS: Record<string, string> = { ...TILE_ICON, ...CARD_ICON };
const path = (d: IconD) => ICONS[d] ?? d;
const Ic = ({ d, size }: { d: IconD; size: number }) => <svg className="lc-ic" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true"><path d={path(d)} /></svg>;
const Chevron = () => <svg className="lc-ic lc-chev" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5 L16 12 L9 19" /></svg>;

export const ListCard = ({ children, label }: { children: ReactNode; label?: string }) => <ul className="lc" aria-label={label}>{children}</ul>;

export interface RowState { tone: StateTone; word: string; /** when it was so */ time?: string | null; /** another mark than the tone's own */ mark?: StateTone }
export interface ListRowProps { icon?: IconD; tone?: Tone; /** in place of the icon: a company's tile, a picture */ lead?: ReactNode; title: ReactNode; sub?: ReactNode;
  state?: RowState; end?: ReactNode; /** a page */ to?: string; /** an address outside the app: opens in a new tab */ href?: string; /** a sheet */ onPress?: () => void; /** a command at once, no page or sheet: no chevron */ onAct?: () => void; /** false: a row that opens its sheet without one */ chevron?: boolean; /** opens in place, under the card */ expanded?: boolean; danger?: boolean; selected?: boolean; label?: string; testID?: string;
  /** a second control beside the row, outside its target (a draft's "…") */ extra?: ReactNode }

/** One row; the whole row is the target. The chevron shows only where a tap leads somewhere. */
export function ListRow({ icon, tone = "grey", lead, title, sub, state, end, to, href, onPress, onAct, chevron = true, expanded, danger, selected, label, testID, extra }: ListRowProps) {
  const inside = (<>
    {lead ?? (icon && <span className={`lc-chip tn-${tone}`} aria-hidden="true"><Ic d={icon} size={20} /></span>)}
    <span className="lc-words"><b>{title}</b>{sub && <>{" "}<span className="lc-sub">{sub}</span></>}</span>
    {state && <>{" "}<span className={`lc-state tn-${state.tone}`}><b><Ic d={STATE_MARK[state.mark ?? state.tone]} size={14} />{state.word}</b>{state.time && <>{" "}<span className="lc-sub">{state.time}</span></>}</span></>}
    {end}
    {chevron && (to || href || onPress) && <Chevron />}
  </>);
  const cls = `lc-row${danger ? " danger" : ""}${selected ? " on" : ""}`;
  return <li className={extra ? "lc-two" : undefined}>{to ? <Link to={to} className={cls} aria-label={label} data-testid={testID}>{inside}</Link>
    : href ? <a href={href} target="_blank" rel="noopener" className={cls} aria-label={label} data-testid={testID}>{inside}<span className="sr-only"> (opens in a new tab)</span></a>
    : onAct ? <button type="button" className={`lc-row${danger ? " danger" : ""}`} aria-pressed={selected} aria-label={label} data-testid={testID} onClick={onAct}>{inside}</button>
    : onPress ? <button type="button" className={cls} aria-haspopup={expanded === undefined ? "dialog" : undefined} aria-expanded={expanded} aria-label={label} data-testid={testID} onClick={onPress}>{inside}</button>
    : <div className={cls} data-testid={testID}>{inside}</div>}{extra}</li>;
}

/** A group's heading, with a count or one small way on at its right. */
export function SectionHead({ children, id, count, countTone, action }: { children: ReactNode; id?: string; count?: ReactNode; countTone?: Tone;
  action?: { label: string; to?: string; onPress?: () => void } }) {
  return (
    <div className="lc-head"><h2 id={id}>{children}</h2>
      {count && <span className={countTone ? `tn-${countTone}` : undefined}>{count}</span>}
      {action && (action.to ? <Link to={action.to}>{action.label}</Link> : <button type="button" onClick={action.onPress}>{action.label}</button>)}</div>
  );
}

export interface CardFact { label: string; value: ReactNode; /** on its way: the value is drawn as a grey bar of its length */ wait?: boolean; icon?: IconD; tone?: Tone; /** the value's own colour: an old check-in */ valueTone?: Tone }
/** Three facts under a card's head. */
export const FactStrip = ({ facts }: { facts: CardFact[] }) => (
  <dl className="lc-facts">{facts.map((f) => (
    <div key={f.label}><dt>{f.icon && <span className={`tn-${f.tone ?? "grey"}`}><Ic d={f.icon} size={14} /></span>}{f.label}</dt><dd className={f.valueTone ? `tn-${f.valueTone}` : undefined}>{f.wait ? <span className="sk sk-t">{f.value}</span> : f.value}</dd></div>))}</dl>
);

/** A page's one state: the ring with its icon, the word, one sentence, the facts. `loading` keeps its height. */
export function StatusCard({ tone, icon, title, line, facts, onPress, loading, label, share, children }: { tone: Tone; icon: IconD; title: string; line?: ReactNode; facts?: CardFact[];
  /** how much of the ring is filled, 0 to 1 (a result: never an alert) */ share?: number; /** rows under the head */ children?: ReactNode;
  onPress?: () => void; loading?: boolean; label?: string }) {
  const id = useId();
  const words = loading ? <span className="lc-words" role="status" aria-label={label ?? "Loading"}><span className="sk sk-line" /><span className="sk sk-line" /></span>
    : <span className="lc-words"><b id={id}>{title}</b>{line && <>{" "}<span className="lc-line">{line}</span></>}</span>;
  const head = (<>
    <span className={`lc-ring tn-${loading ? "grey" : tone}`} aria-hidden="true">
      <svg width="76" height="76" viewBox="0 0 76 76"><circle className="track" cx="38" cy="38" r="35" /><circle className="disc" cx="38" cy="38" r="27" />{!loading && share !== 0 && <circle className="arc" cx="38" cy="38" r="35" pathLength="1" strokeDasharray={`${Math.min(1, share ?? 0.25)} 1`} />}</svg>
      {!loading && <Ic d={icon} size={32} />}</span>
    {words}{onPress && !loading && <Chevron />}
  </>);
  return (
    <section className="lc lc-status" aria-label={label} role={tone === "red" && !loading && share === undefined ? "alert" : undefined}>
      {onPress && !loading ? <button type="button" className="lc-top" aria-haspopup="dialog" onClick={onPress}>{head}</button> : <div className="lc-top">{head}</div>}
      {facts && <FactStrip facts={facts} />}
      {children}
    </section>
  );
}

/** Nothing here yet, or an error: what it is, what comes next, one way on.
 *  @public pages of the clean-up take it next */
export const StateCard = ({ icon = "empty", tone = "grey", title, children, action }: { icon?: IconD; tone?: Tone; title: string; children?: ReactNode; action?: ReactNode }) => (
  <section className="lc lc-none" role={tone === "amber" || tone === "red" ? "alert" : undefined}>
    <span className={`lc-chip big tn-${tone}`} aria-hidden="true"><Ic d={icon} size={28} /></span><b>{title}</b>{children && <p>{children}</p>}{action}</section>
);

/** A list card at its final height while its rows load. */
const Wait = () => <div className="lc-row"><span className="sk sk-box" /><span className="lc-words"><span className="sk sk-line" /><span className="sk sk-line" /></span></div>;
export const ListLoading = ({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) => (
  <div className="lc" role="status" aria-busy="true" aria-label={label}>{Array.from({ length: rows }, (_, i) => <Wait key={i} />)}</div>
);
/** The place of a row that is still on its way, in a list whose other rows are here. */
export const RowWait = () => <li aria-hidden="true"><Wait /></li>;
