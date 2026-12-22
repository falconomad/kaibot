// A rule's way as three or four round marks on one line (clean-up of 22 Dec 2026): Draft, Tested, Result, On paper. A tap opens
// the same steps in full words. The words and `said` carry the state; colour and sign repeat it.
import { VIEW_ICON, type PathMark } from "../lib/rulesview";
import "./tiles.css";
import "./pathmarks.css";

export function PathMarks({ marks, onPress, label }: { marks: PathMark[]; onPress?: () => void; label: string }) {
  const path = <span className="pm" style={{ gridTemplateColumns: `repeat(${marks.length}, minmax(0, 1fr))` }}>{marks.map((m) => (
    <span key={m.title} className="pm-step">
      <span className={`pm-mark tn-${m.tone}`} aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24"><path d={VIEW_ICON[m.icon]} /></svg></span>
      <b aria-hidden={m.said ? true : undefined}>{m.title}</b>{m.said && <span className="sr-only">{m.said}. </span>}{m.note && <span className="pm-note">{m.note}</span>}</span>))}</span>;
  return onPress ? <button type="button" className="lc pm-card" aria-haspopup="dialog" onClick={onPress}><span className="sr-only">{label}: </span>{path}</button>
    : <div className="lc pm-card" role="group" aria-label={label}>{path}</div>;
}
