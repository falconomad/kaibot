// What one account saw must never be shown to the next (audit, 25 Nov 2026): on sign-out, and whenever the signed-in
// account changes in the same tab, every cached RPC answer (the React Query cache: the overview, positions, headlines,
// notices ...) is dropped and the realtime channels are left. The pages under the sign-in gate unmount at the same
// moment (main.tsx Gate), so their own state (the headline card's place in its cycle) goes with them.
// Wired once in main.tsx; unit-tested in session.test.ts.
import type { QueryClient } from "@tanstack/react-query";
import { dropLogoBucket } from "../pwa/logobucket";
import { dropAccountKeys } from "./accountkeys";
import { clearSnapshot } from "./snapshot";

export { watchUser } from "./accountkeys";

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

function safeStorage(): Storage | null {
  try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; }
}
