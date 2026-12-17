// What one account saw must never be shown to the next (audit, 25 Nov 2026): on sign-out, and whenever the signed-in
// account changes in the same tab, every cached RPC answer (the React Query cache: the overview, positions, headlines,
// notices ...) is dropped and the realtime channels are left. The pages under the sign-in gate unmount at the same
// moment (main.tsx Gate), so their own state (the headline card's place in its cycle) goes with them.
// Wired once in main.tsx; unit-tested in session.test.ts.
import type { QueryClient } from "@tanstack/react-query";
import { dropLogoBucket } from "../pwa/logobucket";
import { clearSnapshot } from "./snapshot";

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

/** Drop every cached answer (queries and mutations) and stop the realtime subscriptions. The service worker's logo
 *  bucket goes too: logos are public, but a signed-out device keeps nothing of the account's lists. The stored
 *  last-visit snapshot (lib/snapshot.ts) is deleted with them. */
export function resetUserData(qc: QueryClient, stopRealtime: () => void, storage: Pick<Storage, "length" | "key" | "removeItem"> | null = safeStorage()): void {
  void qc.cancelQueries();
  qc.clear();
  stopRealtime();
  // P7-2 (#1633): the last visit's figures are this account's only
  clearSnapshot();
  void dropLogoBucket();
  dropAccountKeys(storage);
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
function safeStorage(): Storage | null {
  try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; }
}
