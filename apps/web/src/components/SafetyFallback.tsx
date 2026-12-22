// #1443: what the Safety route shows when its chunk cannot load (a weak or cut connection on a first visit). The stop
// control that matters most still works from here: "Pause buying" sends the same command as the Safety page's button
// (kb_command "pause", one key per press until it is answered). Part of the first load, so it is kept small and uses
// only the shared state classes (app.css .state). Tests: safetyfallback.dom.test.tsx.
import { useRef, useState } from "react";
import { api } from "../lib/api";
import { newKey } from "../lib/intentkey";
import { said } from "../lib/writes";

export const SAFETY_FALLBACK_TEXT = "The Safety page couldn't load.";

export function SafetyFallback({ retry }: { retry: () => void }) {
  const [sent, setSent] = useState<"no" | "sending" | "yes" | "failed">("no");
  const [why, setWhy] = useState("");
  const key = useRef(newKey());
  const pause = () => {
    if (sent === "sending" || sent === "yes") return;
    setSent("sending");
    api.command("pause", {}, key.current).then(() => setSent("yes"), (e) => { setWhy(said(e, "Couldn't send the pause. Check the connection and press again.")); setSent("failed"); });
  };
  return (
    <section className="card">
      <div className="state state-error" role="alert" data-part="Safety">
        <b>{SAFETY_FALLBACK_TEXT}</b>{" "}
        <span className="muted">You can still pause buying from here. To sell everything, reload when the connection is back.</span>
        <span>
          <button type="button" className="primary" onClick={pause} disabled={sent === "sending" || sent === "yes"}>
            {sent === "sending" ? "Sending…" : "Pause buying"}
          </button>{" "}
          <button type="button" onClick={retry}>Retry</button>
        </span>
        {sent === "yes" && <span role="status">Pause is sent. The engine picks it up within about 10 seconds.</span>}
        {sent === "failed" && <span role="status" className="warn-text">{why}</span>}
      </div>
    </section>
  );
}
