// v4 accordion (docs/design/mobile_first_v4.md, "Motion: Accordions"): a native <details> so it works without
// JavaScript and with every screen reader; the chevron turns 90° and the content fades in (200 ms). Detail that is
// not the page's one thing lives here, one tap away.
// S7-9 (#1649): the body is rendered only once the fold has been opened, so a closed fold asks the database nothing
// (Safety's "Technical details" polled the AI budget and the summary spend while closed). Once opened it stays
// rendered, so closing and opening again does not reload it.
import { type ReactNode, type SyntheticEvent, createContext, useContext, useState } from "react";

/** Tests that read a page's whole text (pages/testkit `render`, a11y/dom `mount`) set this so a closed fold's body is
 *  in the markup; the app never sets it. */
export const FoldsEager = createContext(false);

export function Accordion({ title, hint, children, open = false, id, className }: { title: ReactNode; hint?: ReactNode; children: ReactNode; open?: boolean; id?: string;
  /** colour v6: a tone (components/tones.css) */ className?: string }) {
  const eager = useContext(FoldsEager);
  const [seen, setSeen] = useState(open);
  if (open && !seen) setSeen(true);
  const onToggle = (e: SyntheticEvent<HTMLDetailsElement>) => { if (e.currentTarget.open && !seen) setSeen(true); };
  return (
    <details className={className ? `acc ${className}` : "acc"} open={open || undefined} id={id} onToggle={onToggle}>
      <summary><span className="acc-title">{title}</span>{hint && <span className="acc-hint">{hint}</span>}</summary>
      <div className="acc-body">{seen || eager ? children : null}</div>
    </details>
  );
}
