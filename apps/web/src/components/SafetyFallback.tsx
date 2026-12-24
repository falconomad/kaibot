// #1443: what the Safety route shows when its chunk cannot load (a weak or cut connection on a first visit) or the page
// breaks while it is drawn. Both controls still work from here: "Pause buying", and "Sell everything" after its question
// (#1974: it is always sendable). They send the same commands as the Safety page's buttons (kb_command, one key each until
// it is answered). Part of the first load, so it is kept small and uses only the shared state classes (app.css .state).
// It also stands in on Safety while the list of runs has not come or can't be read (audit 8, W8-1, W8-6: `text`). The sale
// shares its receipt and its key with the page's own control (lib/commandstore.ts), so going back changes nothing.
// Tests: safetyfallback.dom.test.tsx, commandsafety.dom.test.tsx.
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { NAME } from "../brand/brand";
import { useOnline } from "./online";
import { useCommands } from "../lib/commandstore";
import { OFFLINE, refusedBy, said } from "../lib/writes";

export const SAFETY_FALLBACK_TEXT = "The Safety page couldn't load.";
/** lib/controlwords.ts CANT_TELL, word for word: that module is not in the first load. */
const CANT_TELL = `This page can't tell whether ${NAME} is running. The orders go out once it runs and the market is open.`;
type Kind = "pause" | "flatten_and_stop";

export function SafetyFallback({ retry, text = SAFETY_FALLBACK_TEXT, onHeld }: { retry: () => void; text?: string; /** a question is open or a command is on its way: this must stay */ onHeld?: (on: boolean) => void }) {
  // every rule of what may be sent, and with which key: lib/commandstate.ts
  const c = useCommands(null, null), { main, sale } = c.view, busy = c.sending, online = useOnline();
  const [failed, setFailed] = useState<string | null>(null);
  const [ask, setAsk] = useState(false);
  const held = ask || busy !== null;
  useEffect(() => { onHeld?.(held); }, [held, onHeld]);
  const send = (kind: Kind) => {
    setFailed(null);
    c.send(kind, (key) => api.command(kind, {}, key)).then((sent) => { if (sent) setAsk(false); },
      (e: unknown) => setFailed(said(e, refusedBy(e) ? "The command was refused: nothing was sent to the engine. Try again; if it is refused again, sign out and in." : "No answer came: the command may have arrived. Check the connection and press again.")));
  };
  return (
    <section className="card">
      <div className="state state-error" role="alert" data-part="Safety">
        <b>{text}</b>{" "}
        <span className="muted">{online ? "You can still pause buying or sell everything from here." : OFFLINE.text}</span>
        {ask ? (
          <span role="group" aria-label="Sell everything and end this run?">
            <b>Sell everything and end this run?</b> It is for the run in progress now: it sells everything that run holds and ends it. {CANT_TELL} It cannot be resumed.{sale.note && ` ${sale.note}`}{" "}
            <button type="button" className="primary" autoFocus disabled={!!busy} onClick={() => setAsk(false)}>Keep running</button>{" "}
            <button type="button" className="danger" disabled={!!busy} onClick={() => send("flatten_and_stop")}>{busy ? "Sending…" : "Sell everything and end the run"}</button>
          </span>
        ) : (
          <span>
            <button type="button" className="primary" onPointerDown={c.main.down} onPointerUp={c.main.up} onPointerCancel={c.main.up} onKeyDown={c.main.key} onClick={() => { if (c.main.tap() === "pause") send("pause"); }} disabled={!!busy || !main.on}>{busy === "pause" ? "Sending…" : main.label}</button>{" "}
            <button type="button" className="danger" onClick={() => { setFailed(null); setAsk(true); }} disabled={!sale.on}>Sell everything…</button>{" "}
            <button type="button" onClick={retry}>Retry</button>
          </span>
        )}
        {!main.on && !busy && <span role="status">Pause is sent. The engine picks it up within about 10 seconds while it runs.</span>}
        {sale.text && <span role="status">{sale.text}</span>}
        {failed && <span role="status" className="warn-text">{failed}</span>}
      </div>
    </section>
  );
}
