// D7-19 (#1680, polish_p3_v5.md): a change that may show first and be sent later. The caller has already changed what the
// page shows; this says so in a toast with Undo, and sends the change only when the 6 s are over. Undo puts the page back
// and nothing is sent. If the send fails, the page is put back too and the toast says it was not saved.
//
// Only for the actions Design listed: a ticker added to or removed from a list, a list renamed or deleted. Never for
// Pause buying, Sell everything, a level change, freezing or testing a rule, starting a run, or an engine command
// (optimistic.test.ts keeps the callers to that list).
import { TOAST_ACTION_MS, dismissToast, toast } from "../components/Toast";

export interface Deferred { /** send now (a page is left, another edit comes) */ flush(): void; /** take it back */ undo(): void }

export function sendAfterUndo(text: string, send: () => Promise<unknown>, revert: () => void, ms = TOAST_ACTION_MS): Deferred {
  let done = false;
  const go = () => {
    if (done) return;
    done = true; clearTimeout(t);
    send().catch(() => { revert(); toast("Not saved: the change was put back"); });
  };
  const undo = () => {
    if (done) return;
    done = true; clearTimeout(t); revert(); dismissToast(id);
  };
  const id = toast(text, { label: "Undo", run: undo });
  const t = setTimeout(go, ms);
  return { flush: go, undo };
}
