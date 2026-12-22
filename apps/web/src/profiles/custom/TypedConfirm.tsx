// Save with nets off (profiles_v1.md 3.9): a sheet that lists the nets that are off, each with its one-sentence risk,
// and a field labelled "Type turn off to confirm". The destructive button stays disabled until the field holds exactly
// "turn off" (any case, trimmed: the server's own check). "Keep the nets on" switches them back on and closes.
import { useId, useState } from "react";
import { Sheet } from "../../components/Sheet";
import type { ProfileField } from "./contract";
import { isTurnOff, label, risk } from "./model";

export function TypedConfirm({ open, nets, version, busy, onConfirm, onKeep, onClose }: {
  open: boolean; nets: ProfileField[]; version: number; busy: boolean;
  onConfirm: (typed: string) => void; onKeep: () => void; onClose: () => void;
}) {
  const [typed, setTyped] = useState("");
  const id = useId();
  const ok = isTurnOff(typed);
  const wrong = typed.trim().length > 0 && !ok;
  const n = nets.length;
  const what = `${n} safety net${n === 1 ? "" : "s"} off`;
  const close = () => { setTyped(""); onClose(); };
  return (
    <Sheet open={open} onClose={close} title={`Save with ${what}?`}>
      <div className="cp-confirm">
        {nets.map((f) => (
          <div key={f.key} className="cp-risk pf-net-panel"><b>{label(f)}</b><br />{risk(f)}</div>
        ))}
        <label htmlFor={`${id}-t`} className="cp-lab">Type turn off to confirm</label>
        <input id={`${id}-t`} type="text" autoComplete="off" autoCapitalize="off" spellCheck={false} value={typed} placeholder="turn off"
          data-autofocus aria-invalid={wrong || undefined} aria-describedby={`${id}-why`}
          onChange={(e) => setTyped(e.currentTarget.value)} />
        <span id={`${id}-why`} className={wrong ? "cp-err" : "muted cp-sent"}>
          {wrong ? "Type the two words turn off" : ok ? "" : "The button works once the field says turn off."}
        </span>
        <div className="sheet-actions cp-confirm-actions">
          <button type="button" className="destructive" disabled={!ok || busy} onClick={() => onConfirm(typed)}>
            {busy ? "Saving and testing…" : `Save version ${version} with ${n} net${n === 1 ? "" : "s"} off`}
          </button>
          <button type="button" className="primary" disabled={busy} onClick={() => { setTyped(""); onKeep(); }}>Keep the nets on</button>
        </div>
      </div>
    </Sheet>
  );
}
