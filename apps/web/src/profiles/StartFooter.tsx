// Profiles v1 section 3.2 footer (F1, #1911): the pot, then "Side run" or "Main run" when a run is in progress, the
// start-over warning for a main run, and the start button. Side runs are simulated next to the main run (#1910);
// until the server offers them the choice is shown and greyed with its reason. Never a second engine or account.
import { useState } from "react";
import { VIEW_ICON } from "../lib/rulesview";
import "../components/cards.css";
import { POT_RANGE, clampPot, potText, startView, typedPot } from "./startview";
import type { ProfileStart, RunRole, StartIntent } from "./useStart";

export function PotField({ amount, setAmount, id = "pf-pot" }: { amount: number | null; setAmount: (n: number | null) => void; id?: string }) {
  return (
    <div className="pf-pot">
      <div className="lc-head"><label htmlFor={id}><b>Pot</b></label><span id={`${id}-range`}>{POT_RANGE}</span></div>
      <div className="pf-pot-row">
        <button type="button" aria-label="Less" onClick={() => setAmount(clampPot((amount ?? 0) - 500))}>−</button>
        <input id={id} type="text" inputMode="numeric" className="num" value={potText(amount)}
          onChange={(e) => { setAmount(typedPot(e.target.value)); }}
          onBlur={() => { if (amount !== null) setAmount(clampPot(amount)); }} aria-describedby={`${id}-range`} />
        <button type="button" aria-label="More" onClick={() => setAmount(clampPot((amount ?? 0) + 500))}>+</button>
      </div>
    </div>
  );
}

export function StartFooter({ s, label, intent, disabled = false, note }: {
  s: ProfileStart;
  /** "Start with kaibo default", "Start with Guided · Balanced" */
  label: string;
  intent: Omit<StartIntent, "amount" | "role">;
  disabled?: boolean;
  /** why the start is not possible, in words, shown beside the disabled button */
  note?: string | null;
}) {
  const [role, setRole] = useState<RunRole>(s.sideLive ? "side" : "main");
  // the side run is the first choice. Whether the server offers it can arrive after the page: then the choice moves to it, once,
  // unless the owner chose; it never moves by itself to the main run, which sells
  const [picked, setPicked] = useState(false);
  if (!picked && role === "main" && s.current && s.sideLive) { setPicked(true); setRole("side"); }
  const v = startView(s, role, label, disabled, intent.settings.market_filter === false);
  return (
    <div className="pf-foot">
      <PotField amount={s.amount} setAmount={s.setAmount} />
      {s.current && (
        <div className="seg pf-role" role="radiogroup" aria-label="Where it runs">
          <button type="button" role="radio" aria-checked={role === "side"} disabled={!s.sideLive} onClick={() => { setPicked(true); setRole("side"); }}>Side run</button>
          <button type="button" role="radio" aria-checked={role === "main"} onClick={() => { setPicked(true); setRole("main"); }}>Main run</button>
        </div>
      )}
      {v.side && <p className="pf-cap">{v.side}</p>}
      {v.warn && <div className="startover-warn pf-notice" role="note">
        <svg className="lc-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={VIEW_ICON.warn} /></svg><p style={{ margin: 0 }}><b>{v.warn[0]}</b>{v.warn[1]}</p></div>}
      {v.waiting && <p className="banner warn" role="status" style={{ marginBottom: 0 }}><b>{v.waiting[0]}</b>{v.waiting[1]}</p>}
      {v.error && <p className="loss" role="alert">{v.error}</p>}
      <button type="button" className={v.replacing ? "destructive" : "primary"} disabled={v.blocked}
        onClick={() => { if (s.amount !== null) s.start.mutate({ ...intent, amount: s.amount, role }); }}>{v.button}</button>
      {v.needPot && <p className="pf-cap">{v.needPot}</p>}
      {note && <p className="pf-cap">{note}</p>}
      {v.when && <p className="pf-cap">{v.when}</p>}
    </div>
  );
}
