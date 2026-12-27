// Profiles v1 section 3.2 footer (F1, #1911): the pot, then "Side run" or "Main run" when both are possible or a run
// is in progress, the start-over warning for a main run that replaces one, and the start button, which names what is sent.
// Side runs are simulated next to the main run (#1910); until the server offers them the choice is greyed with its
// reason. Never a second engine or account.
import { useLayoutEffect, useRef } from "react";
import { VIEW_ICON } from "../lib/rulesview";
import "../components/cards.css";
import { POT_RANGE, smallPot, startView, usePotText, useRole } from "./startview";
import type { ProfileStart, StartIntent } from "./useStart";

export function PotField({ amount, setAmount, id = "pf-pot" }: { amount: number | null; setAmount: (n: number | null) => void; id?: string }) {
  const p = usePotText(amount, setAmount), field = useRef<HTMLInputElement>(null);
  /** how far from the end the cursor was when the text was written anew: it stays between the same digits */
  const end = useRef<number | null>(null);
  useLayoutEffect(() => {
    if (end.current === null || !field.current) return;
    const at = Math.max(0, field.current.value.length - end.current); end.current = null;
    field.current.setSelectionRange(at, at);
  });
  return (
    <div className="pf-pot">
      <div className="lc-head"><label htmlFor={id}><b>Pot</b></label><span id={`${id}-range`}>{POT_RANGE}</span></div>
      <div className="pf-pot-row">
        <button type="button" aria-label="Less" onClick={() => p.step(-500)}>−</button>
        <input id={id} ref={field} type="text" inputMode="numeric" className="num" value={p.text} onBlur={p.leave}
          onChange={(e) => { const x = e.target, at = x.value.length - (x.selectionStart ?? x.value.length); if (p.change(x.value, (e.nativeEvent as InputEvent).inputType === "insertFromPaste")) end.current = at; }} aria-describedby={`${id}-range`} />
        <button type="button" aria-label="More" onClick={() => p.step(500)}>+</button>
      </div>
    </div>
  );
}

export function StartFooter({ s, intent, disabled = false, note, rule = null }: {
  s: ProfileStart;
  intent: Omit<StartIntent, "amount" | "role">;
  disabled?: boolean;
  /** why the start is not possible, in words, shown beside the disabled button */
  note?: string | null;
  /** a Custom profile's rule */
  rule?: string | null;
}) {
  const [role, setRole] = useRole(s);
  const small = smallPot(s.amount, intent);
  const v = startView(s, role, disabled, intent.settings.market_filter === false, intent.kind === "custom" ? rule : "trend_momentum");
  return (
    <div className="pf-foot">
      <PotField amount={s.amount} setAmount={s.setAmount} />
      {small && <p className="pf-cap" role="note">{small}</p>}
      {v.choice && (
        <div className="seg pf-role" role="radiogroup" aria-label="Where it runs">
          <button type="button" role="radio" aria-checked={role === "side"} disabled={!s.sideLive} onClick={() => setRole("side")}>Side run</button>
          <button type="button" role="radio" aria-checked={role === "main"} onClick={() => setRole("main")}>Main run</button>
        </div>
      )}
      {v.side && <p className="pf-cap">{v.side}</p>}
      {v.unsure && <p className="pf-cap" role="status">{v.unsure.text}</p>}
      {v.unsure?.again && <button type="button" onClick={() => { void s.runs.refetch(); }}>Try again</button>}
      {v.warn && <div className="startover-warn pf-notice" role="note">
        <svg className="lc-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={VIEW_ICON.warn} /></svg><p style={{ margin: 0 }}><b>{v.warn[0]}</b>{v.warn[1]}</p></div>}
      {v.retired && <p className="banner warn" role="note" style={{ marginBottom: 0 }}>{v.retired}</p>}
      {v.waiting && <p className="banner warn" role="status" style={{ marginBottom: 0 }}><b>{v.waiting[0]}</b>{v.waiting[1]}</p>}
      {v.error && <p className="loss" role="alert">{v.error}</p>}
      <button type="button" className={v.replacing ? "destructive" : "primary"} disabled={v.blocked}
        onClick={() => { if (s.amount !== null && role) s.start.mutate({ ...intent, amount: s.amount, role }); }}>{v.button}</button>
      {v.needPot && <p className="pf-cap" role="status">{v.needPot}</p>}
      {note && <p className="pf-cap">{note}</p>}
      {v.when && <p className="pf-cap">{v.when}</p>}
    </div>
  );
}
