// W4-09 (#1189): one idempotency key per intent. A click, a double click or a retry of the same command (same kind and
// payload) reuses the key until that intent is answered; a new intent after it gets a new key. Pure: intentkey.test.ts.

/** A random key; crypto.randomUUID where the page has it (secure contexts), else 128 random bits from getRandomValues. */
export function newKey(): string {
  const c = globalThis.crypto;
  if (typeof c?.randomUUID === "function") return c.randomUUID();
  const b = new Uint8Array(16);
  if (typeof c?.getRandomValues === "function") c.getRandomValues(b);
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

/** Keys by intent: `key(kind, payload)` gives the same key until `done(kind, payload)` forgets it. */
export function intentKeys(make: () => string = newKey, keepMs = Infinity, now: () => number = Date.now) {
  const keys = new Map<string, { v: string; at: number }>();
  const id = (kind: string, payload: Record<string, unknown> = {}) => `${kind}:${JSON.stringify(payload)}`;
  return {
    key(kind: string, payload?: Record<string, unknown>) {
      const k = id(kind, payload);
      let e = keys.get(k);
      if (!e || now() - e.at > keepMs) { e = { v: make(), at: now() }; keys.set(k, e); }
      return e.v;
    },
    done(kind: string, payload?: Record<string, unknown>) { keys.delete(id(kind, payload)); },
  };
}

/** Keys that outlive the page, for a start: when no answer came and the owner leaves the page and starts the same again,
 *  the server must see the same start, not a second one. Forgotten with the answer, or after half an hour: then the page
 *  shows the run that did start, and the same start again is meant as a new one. */
export const lastingKeys = intentKeys(newKey, 30 * 60_000);
