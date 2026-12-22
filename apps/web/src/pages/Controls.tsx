// The run's controls (Safety): pause or resume entries, flatten and stop. The level moved to the Rule page (#1340).
// What they send and say is lib/useControls.ts, which the phone app runs too; this file is only how they look here.
import { Link } from "react-router-dom";
import { Sheet } from "../components/Sheet";
import { CardHead, IconChip, TILE_ICON } from "../components/Tiles";
import type { Overview, Run } from "../lib/api";
import { CONTROL_WORDS, FLATTEN_MORE, FLATTEN_TEXT, endedText, useControls, type ControlsState } from "../lib/useControls";

export function Controls({ run, overview }: { run: Run; overview: Overview }) {
  const c = useControls(run, overview);
  return (
    <section className="card ti-card tn-blue" aria-labelledby="ctl-h">
      <CardHead icon="sliders" id="ctl-h">Controls</CardHead>
      <p className="muted" style={{ marginTop: 0, fontSize: "var(--t-sm)" }}>{CONTROL_WORDS.lead}</p>
      {c.ended ? <p>{endedText(run)}</p> : (
        <div style={{ display: "flex", gap: "var(--sp-3)", flexWrap: "wrap", alignItems: "center" }}>
          <button className="full-sm" disabled={c.busy} aria-busy={c.toggling || undefined} onClick={c.togglePause}>{!c.toggling && <svg className="ctl-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={TILE_ICON[c.pc.kind === "pause" ? "pause" : "play"]} /></svg>}{c.toggling ? CONTROL_WORDS.sending : c.pc.label}</button>
          {c.flat !== "none" ? null : <button className="danger full-sm" aria-haspopup="dialog" onClick={() => c.setConfirm(true)}>{CONTROL_WORDS.sell}</button>}
          {/* #1340: the level is changed on the Rule page, in a sheet with a confirmation and a receipt */}
          <Link to="/rule" className="full-sm" style={{ fontSize: "var(--t-sm)", display: "inline-flex", alignItems: "center", minHeight: 44 }}>{CONTROL_WORDS.level}</Link>
        </div>
      )}
      {c.line && <p className={`muted pause-line ${c.line.tone === "warn" ? "warn-text" : ""}`} role="status" style={{ fontSize: "var(--t-sm)", margin: "var(--sp-2) 0 0" }}>{c.line.text}</p>}
      <FlattenSheet c={c} />
      {c.levelLine && <p className="muted" style={{ fontSize: "var(--t-cap)" }}>{c.levelLine}</p>}
      {c.flat !== "none" && !c.ended && (
        <p className={c.flat === "sent" ? "banner" : "banner warn"} role="status" style={{ marginBottom: 0 }}>
          <b>{FLATTEN_TEXT[c.flat]}</b>{c.flat === "waiting" ? <> {FLATTEN_MORE}</> : null}</p>
      )}
      {c.error && !c.confirm && <p className="loss" role="alert">{c.error}</p>}
      {c.waitingFor && <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{c.waitingFor}</p>}
    </section>
  );
}

/** #1323 (UI-05): the confirmation as a sheet: the count and value from the book, the real time the sales go out, that
 *  the run cannot be resumed. The button never waits for the book (#1971): it is the
 *  emergency sale, and the engine sells from its own books. Focus starts on "Keep running"; Escape and the scrim close it (components/Sheet). */
function FlattenSheet({ c }: { c: ControlsState }) {
  const w = c.words();
  return (
    <Sheet open={c.confirm} onClose={() => c.setConfirm(false)} title={<span className="ti-head mt-0" style={{ marginBottom: 0 }}><IconChip icon="warn" tone="red" size="l" /><span>{w.title}</span></span>}>
      <p>{w.what}{c.holdsLoading && <span className="muted" role="status"> {CONTROL_WORDS.loading}</span>}</p>
      {w.when && <p>{w.when}</p>}
      <p><b>{w.ends}</b></p>
      {c.error && <p className="loss" role="alert">{c.error}</p>}
      <div className="sheet-actions">
        <button type="button" className="primary" data-autofocus onClick={() => c.setConfirm(false)}>{CONTROL_WORDS.keep}</button>
        <button type="button" className="danger" disabled={c.busy} onClick={c.sellEverything}>{c.busy ? CONTROL_WORDS.sending : w.confirm}</button>
      </div>
    </Sheet>
  );
}
