// The two parts of "what one account saw is never shown to the next" (lib/session.ts) that do not need a browser: the
// phone app uses them too.
type AuthLike = {
  onAuthStateChange: (cb: (event: string, session: { user?: { id?: string } | null } | null) => void) =>
    { data: { subscription: { unsubscribe: () => void } } };
};

/** Calls `reset` on SIGNED_OUT and when the signed-in user's id changes from one account to another (or to none). A
 *  first sign-in from signed out has nothing of anyone's to drop. Returns the unsubscribe. */
export function watchUser(auth: AuthLike, reset: () => void): () => void {
  let last: string | null = null;
  const { data } = auth.onAuthStateChange((event, session) => {
    const id = session?.user?.id ?? null;
    if (event === "SIGNED_OUT" || (last !== null && id !== last)) reset();
    last = id;
  });
  return () => data.subscription.unsubscribe();
}

/** W6-12 (#1598): the account's own keys in localStorage (`kb.run`, `kb.lastLook.<run>`, `kb.rules.drafts.v1`,
 *  `kb.push.*`) go at sign-out too. The device's own settings (`kb-theme`, `kb-pause-animations`, written with a dash)
 *  stay. */
export function dropAccountKeys(storage: Pick<Storage, "length" | "key" | "removeItem"> | null): void {
  if (!storage) return;
  try {
    const mine: string[] = [];
    for (let i = 0; i < storage.length; i++) { const k = storage.key(i); if (k?.startsWith("kb.")) mine.push(k); }
    for (const k of mine) storage.removeItem(k);
  } catch { /* storage blocked: nothing kept there */ }
}
