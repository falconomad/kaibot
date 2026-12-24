// Save with nets off (profiles_v1.md 3.9; INTERACTIONS.md "Typed confirm"): a sheet that lists the nets that are off,
// each with its risk, and a real text field labelled "Type turn off to confirm". Eight letter boxes fill as the words
// are typed and a lock opens letter by letter (decorative; the status line says "4 to go"). The destructive button
// unlocks only on "turn off" (any case, trimmed: the server's own check). "Keep the nets on" switches them back on.
import { useId, useState } from "react";
import { Sheet } from "../../components/Sheet";
import type { ProfileField } from "./contract";
import { CONFIRM_LABELS, confirmView } from "./confirm";
import { CONFIRM_WORDS, label, risk } from "./model";

export function TypedConfirm({ open, nets, busy, onConfirm, onKeep, onClose }: {
  open: boolean; nets: ProfileField[]; busy: boolean;
  onConfirm: (typed: string) => void; onKeep: () => void; onClose: () => void;
}) {
  const [typed, setTyped] = useState("");
  if (!open && typed) setTyped(""); // saved or closed: the next question asks for its words again
  const id = useId();
  const v = confirmView(typed, nets.length, busy);
  const { ok, m, wrong } = v;
  const close = () => { setTyped(""); onClose(); };
  return (
    <Sheet open={open} onClose={close} title={v.title}>
      <div className="cp-confirm">
        <span className={`cp-lockpic${ok ? " open" : ""}`} aria-hidden="true">
          <svg viewBox="0 0 56 60" width="56" height="60">
            <g className="shackle" style={{ transform: `translateY(${-m * 0.7}px) rotate(${ok ? -18 : 0}deg)` }}><path d="M16 30 V20 A12 12 0 0 1 40 20 V30" /></g>
            <rect x="9" y="30" width="38" height="25" rx="7" />
          </svg>
        </span>
        {nets.map((f) => (
          <div key={f.key} className="cp-risk"><b>{label(f)}</b><br />{risk(f)}</div>
        ))}
        <label htmlFor={`${id}-t`} className="cp-lab">{CONFIRM_LABELS.type}</label>
        <span className="cp-letters" aria-hidden="true">
          {CONFIRM_WORDS.split("").map((c, i) => <span key={i} className={c === " " ? "gap" : i < m ? "in" : undefined}>{c === " " ? "" : c}</span>)}
        </span>
        <input id={`${id}-t`} type="text" autoComplete="off" autoCapitalize="off" spellCheck={false} value={typed} placeholder="turn off"
          data-autofocus aria-invalid={wrong || undefined} aria-describedby={`${id}-why`}
          onChange={(e) => setTyped(e.currentTarget.value)} />
        <span id={`${id}-why`} role="status" className={wrong ? "cp-err" : "muted cp-sent"}>{v.left}</span>
        <div className="sheet-actions cp-confirm-actions">
          <button type="button" className="destructive" disabled={!ok || busy} onClick={() => onConfirm(typed)}>
            {v.button}
          </button>
          <button type="button" className="primary" disabled={busy} onClick={() => { setTyped(""); onKeep(); }}>{CONFIRM_LABELS.keep}</button>
        </div>
      </div>
    </Sheet>
  );
}
