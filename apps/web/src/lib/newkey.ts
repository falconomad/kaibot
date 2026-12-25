// The random part of lib/intentkey.ts, alone: the first load needs only this (size budget, #297). Tested in intentkey.test.ts.

/** A random key; crypto.randomUUID where the page has it (secure contexts), else 128 random bits from getRandomValues. */
export function newKey(): string {
  const c = globalThis.crypto;
  if (typeof c?.randomUUID === "function") return c.randomUUID();
  const b = new Uint8Array(16);
  if (typeof c?.getRandomValues === "function") c.getRandomValues(b);
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256);
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}
