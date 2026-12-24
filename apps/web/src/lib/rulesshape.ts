// The Rules page is drawn once, whole (owner's recording, 24 Dec 2026: two grey rows became one line of words, and the old
// rule cards and the stock lists popped in under them). Its groups are asked for at the same moment; until they are here
// the page shows the same groups in grey, each as long as the last time on this device. One that does not answer keeps
// the others away for WHOLE_MS at most; from then on each group comes when it can.
import { useEffect, useState } from "react";

/** Rows in: my rules, my old rule cards, my stock lists. */
export type RulesShape = [mine: number, cards: number, lists: number];
const KEY = "kb.rules.shape", WHOLE_MS = 4_000, FIRST: RulesShape = [0, 2, 1];

export function readShape(store: Pick<Storage, "getItem"> | undefined = globalThis.localStorage): RulesShape {
  try {
    const v: unknown = JSON.parse(store?.getItem(KEY) ?? "null");
    if (Array.isArray(v) && v.length === 3 && v.every((n) => Number.isInteger(n) && n >= 0)) return v.map((n) => Math.min(n, 12)) as RulesShape;
  } catch { /* the first visit's */ }
  return FIRST;
}

/** `now`: this visit's rows once both answers are in, else null. The shape to draw in grey, or null: draw the page. */
export function useRulesShape(now: RulesShape | null): RulesShape | null {
  const [shape] = useState(() => readShape()), [late, setLate] = useState(false), known = now && JSON.stringify(now);
  useEffect(() => { const t = setTimeout(() => setLate(true), WHOLE_MS); return () => clearTimeout(t); }, []);
  useEffect(() => { if (known) try { localStorage.setItem(KEY, known); } catch { /* the next visit guesses */ } }, [known]);
  return now || late ? null : shape;
}
