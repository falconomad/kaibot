// The tapped tab or segment lights up in the tap's own frame. The page behind it is drawn as a transition, which
// may take a few frames (and waits for a page file still on its way); until then nothing on the screen answered the
// finger. Dropped when the address changes, and when the page it stands on is left (a page stays mounted while it is away,
// components/KeptPages.tsx). Not for the desktop's
// top row (Product, 23 Dec 2026): it answers quickly as it is, and marking it first brought the page later on slow machines.
// In the first load (the shell), so it is kept tiny.
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

interface Tap { button: number; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean; altKey: boolean }

/** `on`: what was tapped and is not shown yet, or null. `tap`: call it in the link's onClick. */
export function useTapped() {
  const { key } = useLocation();
  const [t, setT] = useState<{ on: string; key: string } | null>(null);
  useEffect(() => () => setT(null), []);
  return { on: t?.key === key ? t.on : null,
    // a click that opens another window is not a change of page here
    tap: (e: Tap, on: string) => { if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) setT({ on, key }); } };
}
