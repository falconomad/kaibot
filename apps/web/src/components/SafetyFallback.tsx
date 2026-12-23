// #1443: what the Safety route shows when its chunk cannot load (a weak or cut connection on a first visit) or the page
// breaks while it is drawn. Both controls still work from here: "Pause buying", and "Sell everything" after its question
// (#1974: it is always sendable). They send the same commands as the Safety page's buttons (kb_command, one key each until
// it is answered). Part of the first load, so it is kept small and uses only the shared state classes (app.css .state).
// It also stands in on Safety while the list of runs has not come or can't be read (audit 8, W8-1, W8-6: `text`). The sale
// shares its receipt and its key with the page's own control (lib/salereceipt.ts), so it is never sent twice by going back.
// Tests: safetyfallback.dom.test.tsx, commandsafety.dom.test.tsx.
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { NAME } from "../brand/brand";
import { newKey } from "../lib/intentkey";
import { isFor, saleAnswered, saleKey, useSale } from "../lib/salereceipt";
import { said } from "../lib/writes";

export const SAFETY_FALLBACK_TEXT = "The Safety page couldn't load.";
/** lib/controlwords.ts CANT_TELL, word for word: that module is not in the first load. */
const CANT_TELL = `This page can't tell whether ${NAME} is running. The orders go out once it runs and the market is open.`;
type Kind = "pause" | "flatten_and_stop";
const SENT = { pause: "Pause is sent.", flatten_and_stop: "Sell everything is sent." };

export function SafetyFallback({ retry, text = SAFETY_FALLBACK_TEXT, onHeld }: { retry: () => void; text?: string; /** a question is open or a command is on its way: this must stay */ onHeld?: (on: boolean) => void }) {
  const [busy, setBusy] = useState<Kind | null>(null);
  const [done, setSent] = useState<Kind[]>([]), sale = useSale();
  const sent = isFor(sale, null) && sale.at !== null && !done.includes("flatten_and_stop") ? [...done, "flatten_and_stop" as const] : done;
  const [failed, setFailed] = useState<string | null>(null);
  const [ask, setAsk] = useState(false);
  const pauseKey = useRef(newKey()), out = useRef(false), held = ask || busy !== null;
  useEffect(() => { onHeld?.(held); }, [held, onHeld]);
  const send = (kind: Kind) => {
    if (out.current || sent.includes(kind)) return;
    out.current = true; setBusy(kind); setFailed(null);
    const key = kind === "pause" ? pauseKey.current : saleKey(null);
    api.command(kind, {}, key).then(() => { if (kind !== "pause") saleAnswered(key); setSent((s) => [...s, kind]); setAsk(false); },
      (e: unknown) => setFailed(said(e, `Couldn't send ${kind === "pause" ? "the pause" : "it"}. Check the connection and press again.`)))
      .finally(() => { out.current = false; setBusy(null); });
  };
  return (
    <section className="card">
      <div className="state state-error" role="alert" data-part="Safety">
        <b>{text}</b>{" "}
        <span className="muted">You can still pause buying or sell everything from here.</span>
        {ask ? (
          <span role="group" aria-label="Sell everything and end this run?">
            <b>Sell everything and end this run?</b> It sells everything the run holds and ends it. {CANT_TELL} It cannot be resumed.{" "}
            <button type="button" className="primary" autoFocus disabled={!!busy} onClick={() => setAsk(false)}>Keep running</button>{" "}
            <button type="button" className="danger" disabled={!!busy} onClick={() => send("flatten_and_stop")}>{busy ? "Sending…" : "Sell everything and end the run"}</button>
          </span>
        ) : (
          <span>
            <button type="button" className="primary" onClick={() => send("pause")} disabled={!!busy || sent.includes("pause")}>{busy === "pause" ? "Sending…" : "Pause buying"}</button>{" "}
            <button type="button" className="danger" onClick={() => { setFailed(null); setAsk(true); }} disabled={!!busy || sent.includes("flatten_and_stop")}>Sell everything…</button>{" "}
            <button type="button" onClick={retry}>Retry</button>
          </span>
        )}
        {sent.map((k) => <span key={k} role="status">{SENT[k]} The engine picks it up within about 10 seconds while it runs.</span>)}
        {failed && <span role="status" className="warn-text">{failed}</span>}
      </div>
    </section>
  );
}
