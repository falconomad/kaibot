// Pieces the Custom wizard and dashboard share (#1913, #1914): the capability query, the missing state, the save line,
// the nets-off list and the Which stocks sheet (its own lazy chunk).
import { Go } from "../../components/Signs";
import { Suspense, lazy } from "react";
import type { Capabilities } from "./contract";
import { label } from "./model";
import { MISSING, saveText } from "./useCaps";
import type { useCustom, SaveState } from "./useCustom";
import { fromSettings, toSettings, waysOpen } from "./universe";
import type { UniTab } from "./useUniverse";

// #1914: the universe picker is its own chunk, fetched when it is first opened (profiles_v1.md section 7)
const UniversePicker = lazy(() => import("./UniversePicker").then((m) => ({ default: m.UniversePicker })));

/** The Which stocks sheet over the wizard or the dashboard; Done writes the five universe settings into the draft. */
export function Universe({ c, caps, open, tab, onClose }: { c: ReturnType<typeof useCustom>; caps: Capabilities; open: boolean; tab?: UniTab; onClose: () => void }) {
  if (!open) return null;
  return (
    <Suspense fallback={null}>
      <UniversePicker open={open} tab={tab} ways={waysOpen(caps)} value={fromSettings(c.eff)} onClose={onClose} onDone={(u) => { c.setMany(toSettings(u)); onClose(); }} />
    </Suspense>
  );
}
export function Missing() {
  return <section className="card cp-missing" role="status"><b>{MISSING}</b></section>;
}

export function SaveLine({ state, tests }: { state: SaveState; /** the saved version goes to its test on past prices; undefined: this server has none */ tests?: boolean }) {
  const t = saveText(state, tests);
  if (t) return t.bad ? <p className="cp-err" role="alert">{t.text}</p> : <p className="cp-status" role="status">{t.text}</p>;
  return <p className="sr-only" role="status" />;
}

/** The nets that are off, or that every net is on (Review, the summary card and sheet). */
export function NetsOff({ c, onChange }: { c: ReturnType<typeof useCustom>; onChange?: () => void }) {
  if (!c.offFields.length) return <p className="cp-allon">Every safety net is on.</p>;
  return (
    <div className="cp-netsoff">
      <b>Safety nets off: {c.offFields.length}</b>
      <ul>{c.offFields.map((f) => <li key={f.key}>{label(f)}</li>)}</ul>
      {onChange && <button type="button" className="linkbtn" onClick={onChange}>Change<Go /></button>}
    </div>
  );
}

