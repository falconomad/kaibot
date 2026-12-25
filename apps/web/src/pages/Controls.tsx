// The run's controls (Safety): pause or resume entries, flatten and stop. The level moved to the Rule page (#1340).
// What they send and say is lib/useControls.ts, which the phone app runs too; this file is only how they look here:
// one main button with its caption, then the sale as a row of its own (owner, 22 Dec 2026).
import { ListCard, ListRow } from "../components/Cards";
import { Sheet } from "../components/Sheet";
import { IconChip, TILE_ICON } from "../components/Tiles";
import type { Overview, Run } from "../lib/api";
import { unreadSale } from "../lib/controlwords";
import { SELL_NOTE, pauseCaption } from "../lib/safetycards";
import { CONTROL_WORDS, FLATTEN_MORE, endedText, useControls, type ControlsState } from "../lib/useControls";

/** The finger tells its button what the words were when it went down (lib/commandstate.ts, rule a). */
const fingers = (b: ControlsState["onMain"]) => ({ onPointerDown: b.down, onPointerUp: b.up, onPointerCancel: b.up, onPointerLeave: b.up, onKeyDown: b.key, onClick: b.tap });

export function Controls({ run, overview, dbDown, unread, caption = pauseCaption(false, true) }: { run: Run; /** undefined: not read */ overview: Overview | undefined; dbDown?: boolean; /** the list of runs could not be read again */ unread?: boolean; /** what holds under the button now */ caption?: string }) {
  const c = useControls(run, overview, dbDown);
  return (
    <section className="ctl" aria-label="Controls">
      {c.ended ? <p>{endedText(run)}</p> : (<>
        <button type="button" className="primary ctl-main" disabled={c.busy || !c.main.on} aria-busy={c.toggling || undefined} aria-describedby="ctl-cap" {...fingers(c.onMain)}>
          {!c.toggling && <svg className="lc-ic" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path d={TILE_ICON[c.main.kind === "pause" ? "pause" : "play"]} /></svg>}{c.toggling ? CONTROL_WORDS.sending : c.main.label}</button>
        <p id="ctl-cap" className="ctl-cap">{caption}</p>
      </>)}
      {c.line && <p className={`ctl-cap pause-line${c.line.tone === "warn" ? " warn-text" : ""}`} role="status">{c.line.text}</p>}
      {c.back && !c.ended && <button type="button" className="ctl-back" disabled={c.busy} {...fingers(c.onBack)}>{c.back.label}</button>}
      {c.moved && <p className="ctl-cap warn-text" role="status">{c.moved}</p>}
      {c.error && !c.confirm && <p className="loss" role="alert">{c.error}</p>}
      {c.sellRow && <ListCard><ListRow danger icon="exit" tone="red" title={c.sellRow} sub={SELL_NOTE} onPress={() => c.setConfirm(true)} /></ListCard>}
      <FlattenSheet c={c} unread={unread ? unreadSale(run) : null} />
      {c.flatText && !c.ended && (
        <p className={c.flat === "sent" ? "banner" : "banner warn"} role="status" style={{ marginBottom: 0 }}>
          <b>{c.flatText}</b>{c.flat === "waiting" ? <> {FLATTEN_MORE}</> : null}</p>
      )}
      {c.levelLine && <p className="ctl-cap">{c.levelLine}</p>}
      {c.waitingFor && <p className="ctl-cap">{c.waitingFor}</p>}
    </section>
  );
}

/** #1323 (UI-05): the confirmation as a sheet: the count and value from the book, the real time the sales go out, that
 *  the run cannot be resumed. The button never waits for the book (#1971): it is the
 *  emergency sale, and the engine sells from its own books. Focus starts on "Keep running"; Escape and the scrim close it (components/Sheet). */
function FlattenSheet({ c, unread }: { c: ControlsState; unread: string | null }) {
  const w = c.words();
  return (
    <Sheet open={c.confirm} onClose={() => c.setConfirm(false)} title={<span className="ti-head mt-0" style={{ marginBottom: 0 }}><IconChip icon="warn" tone="red" size="l" /><span>{w.title}</span></span>}>
      <p>{w.what}{c.holdsLoading && <span className="muted" role="status"> {CONTROL_WORDS.loading}</span>}</p>
      {w.when && <p>{w.when}</p>}
      {c.againNote && <p className="warn-text">{c.againNote}</p>}
      {w.behind && <p className="warn-text">{w.behind}</p>}
      <p><b>{w.ends}</b></p>
      {unread && <p className="warn-text">{unread}</p>}
      {c.error && <p className="loss" role="alert">{c.error}</p>}
      <div className="sheet-actions">
        <button type="button" className="primary" data-autofocus onClick={() => c.setConfirm(false)}>{CONTROL_WORDS.keep}</button>
        <button type="button" className="danger" disabled={c.busy} onClick={c.sellEverything}>{c.busy ? CONTROL_WORDS.sending : w.confirm}</button>
      </div>
    </Sheet>
  );
}
