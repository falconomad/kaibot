// One safety check as a tile that turns over (M38 colour v6, owner 22 Dec 2026: passed tiles nearly the page's dark; a
// failing one keeps a strong amber or red with a warning triangle and says its problem on the front). The whole tile is
// one button (aria-expanded) that a screen reader hears whole ("Backup guard: watching · 20 s ago. OK"); the two faces
// are its picture. Turned over, "Details" opens the check's sheet, as the row did.
import { useState, type ReactNode } from "react";
import { IconChip } from "./Tiles";
import { Sheet } from "./Sheet";
import { CHECK_WORD, type CheckState } from "../lib/safetychecks";

const TONE = { ok: "green", problem: "red", unknown: "amber", asleep: "grey" } as const;

export function CheckTile({ state, name, line, word, children, id, ...ctl }: { state: CheckState; name: string; line: string; children: ReactNode; id?: string;
  /** another word for the state than CHECK_WORD's ("Not in use") */ word?: string;
  open?: boolean; setOpen?: (v: boolean) => void }) {
  const [own, setOwn] = useState(false);
  const [over, setOver] = useState(false);
  const open = ctl.open ?? own, setOpen = ctl.setOpen ?? setOwn;
  const needs = state === "problem" || state === "unknown";   // its way out stays one tap away, as on the row before
  const said = word ?? CHECK_WORD[state];
  const icon = <IconChip icon={state === "ok" || state === "asleep" ? "safety" : "warn"} size="l" tone={TONE[state]} tick={state === "ok"} />;
  return (
    <li id={id} className={`ck ck-${state}${over ? " over" : ""}`} data-state={state}>
      <button type="button" className="ck-flip" aria-expanded={over} onClick={() => setOver((v) => !v)}>
        <span className="sr-only">{name} {line} {said}</span>
      </button>
      <div className="ck-in" aria-hidden="true">
        <span className="ck-face">{icon}<b>{name}</b>{state !== "ok" && <span className="ck-line">{state === "asleep" ? said : line}</span>}{needs && <span className="ck-room" />}</span>
        <span className="ck-face ck-back"><b>{name}</b><span className="ck-line">{line}</span><span className="ck-room" /></span>
      </div>
      {(over || needs) && <button type="button" className="ck-more" aria-haspopup="dialog" aria-label={`Details: ${name}`} onClick={() => setOpen(true)}>Details ›</button>}
      <Sheet open={open} onClose={() => setOpen(false)} title={name}>{children}</Sheet>
    </li>
  );
}
