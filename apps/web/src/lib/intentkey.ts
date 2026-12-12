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
export function intentKeys(make: () => string = newKey) {
  const keys = new Map<string, string>();
  const id = (kind: string, payload: Record<string, unknown> = {}) => `${kind}:${JSON.stringify(payload)}`;
  return {
    key(kind: string, payload?: Record<string, unknown>) {
      const k = id(kind, payload);
      let v = keys.get(k);
      if (!v) { v = make(); keys.set(k, v); }
      return v;
    },
    done(kind: string, payload?: Record<string, unknown>) { keys.delete(id(kind, payload)); },
  };
}
