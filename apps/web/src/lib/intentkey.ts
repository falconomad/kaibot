// W4-09 (#1189): one idempotency key per intent. A click, a double click or a retry of the same command (same kind and
// payload) reuses the key until that intent is answered; a new intent after it gets a new key. Pure: intentkey.test.ts.

import { newKey } from "./newkey";

export { newKey };

/** Keys by intent: `key(kind, payload)` gives the same key until `done(kind, payload)` forgets it. */
export function intentKeys(make: () => string = newKey, keepMs = Infinity, now: () => number = Date.now) {
  const keys = new Map<string, { v: string; at: number; name?: unknown }>();
  const id = (kind: string, payload: Record<string, unknown> = {}) => `${kind}:${JSON.stringify(payload)}`;
  const entry = (kind: string, payload?: Record<string, unknown>) => {
    const k = id(kind, payload);
    let e = keys.get(k);
    if (!e || now() - e.at > keepMs) { e = { v: make(), at: now() }; keys.set(k, e); }
    return e;
  };
  return {
    key(kind: string, payload?: Record<string, unknown>) { return entry(kind, payload).v; },
    /** The key and the run it names: a retry sends the name its key first went out with, whatever the screen shows by then. So
     *  a start whose answer was lost is never taken for a second one, and the server never sees one key with two names. */
    named<T>(kind: string, payload: Record<string, unknown>, name: T): [string, T] {
      const e = entry(kind, payload);
      if (!("name" in e)) e.name = name;
      return [e.v, e.name as T];
    },
    done(kind: string, payload?: Record<string, unknown>) { keys.delete(id(kind, payload)); },
    /** every key: what was meant before is over, so the same press later is a new one */
    clear() { keys.clear(); },
  };
}

/** Keys that outlive the page, for a start: when no answer came and the owner leaves the page and starts the same again,
 *  the server must see the same start, not a second one. Forgotten with the answer, or after half an hour: then the page
 *  shows the run that did start, and the same start again is meant as a new one. */
export const lastingKeys = intentKeys(newKey, 30 * 60_000);
