// Pieces the Custom wizard and dashboard share (#1913, #1914): the capability query, the missing state, the save line,
// the nets-off list and the Which stocks sheet (its own lazy chunk).
import { useQuery } from "@tanstack/react-query";
import { Suspense, lazy } from "react";
import { Go } from "../../components/Signs";
import { NAME } from "../../brand/brand";
import type { Capabilities } from "./contract";
import { label, withDailyStop } from "./model";
import { profilesRpc } from "./profilesRpc";
import type { useCustom, SaveState } from "./useCustom";
import { fromSettings, toSettings, waysOpen } from "./universe";
import type { UniTab } from "./UniversePicker";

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
export const universeLive = (caps: Capabilities) => !!caps.fields.find((f) => f.key === "universe")?.live;

export const CAPS_KEY = ["profiles", "capabilities"] as const;
export const profileKey = (id: number) => ["profiles", "profile", id] as const;
export const MISSING = `Custom arrives with the next ${NAME} release: the server cannot list its settings yet. Nothing was changed.`;
const LABELLED = "Results of this run are labelled Custom paper run: not tested.";
export const testedWords = (on: boolean) => (on ? `The test counts as an idea tested in Custom's own family. ${LABELLED}` : LABELLED);

export function useCaps() {
  return useQuery({ queryKey: CAPS_KEY, queryFn: async () => { const c = await profilesRpc.capabilities(); return c && withDailyStop(c); }, staleTime: 5 * 60_000 });
}

export function Missing() {
  return <section className="card cp-missing" role="status"><b>{MISSING}</b></section>;
}

export function SaveLine({ state, tests }: { state: SaveState; /** the saved version goes to its test on past prices; undefined: this server has none */ tests?: boolean }) {
  if (state.kind === "saved") return <p className="cp-status" role="status">{state.changed ? `Version ${state.version} saved${tests === undefined ? "." : tests ? ". Your Mac tests it on the next weekday." : ", not tested on past prices."}` : "Nothing changed, so nothing was saved."}</p>;
  if (state.kind === "refused") return <p className="cp-err" role="alert">{state.text}</p>;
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

