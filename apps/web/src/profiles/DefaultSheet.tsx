// Profiles v1 section 3.2 (F1, #1911): "kaibo does it all." Every setting and safety net of kaibo default in plain
// words with its number (lib/safetynets.ts, BOOK_LEVELS at Balanced), then the pot and the start. Opens from the
// picker (Next on kaibo default) and from "What is in kaibo default?" (then without the start: `s` is absent).
import { NAME } from "../brand/brand";
import { Sheet } from "../components/Sheet";
import { NetRows } from "./NetRows";
import { StartFooter } from "./StartFooter";
import type { ProfileStart } from "./useStart";

export function DefaultSheet({ open, onClose, s }: { open: boolean; onClose: () => void; s?: ProfileStart }) {
  return (
    <Sheet open={open} onClose={onClose} title={`${NAME} does it all.`}>
      <p className="pf-lead">You choose the pot. {NAME} chooses the stocks, buys, sells and watches itself. Every safety net is on and cannot be
        switched off in this profile.</p>
      <NetRows level="balanced" />
      {s && <div className="pf-sheet-foot"><StartFooter s={s} label={`Start with ${NAME} default`} intent={{ kind: "default", settings: {} }} /></div>}
    </Sheet>
  );
}
