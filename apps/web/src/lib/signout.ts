// W6-31 (#1599): signing out also stops this device's notifications. S7-26 (#1659) left one Sign out per screen size
// (More's on phones, the account menu's from 761 px); both come here so neither forgets the notifications.
// The work and its words load only when someone signs out (first-load budget: lib/leaving.ts). It takes a moment (up to
// 5 s on a bad connection), so the tap is answered at once: the page dims (<html data-leaving>, navtransitions.css)
// until the gate draws the sign-in page (main.tsx).
import { supa } from "./api";

export async function signOutHere(): Promise<void> {
  const root = document.documentElement.dataset;
  if (root.leaving) return;
  root.leaving = "1";
  const gone = await import("./leaving").then((m) => m.leave(), () => supa.auth.signOut().then((r) => !r?.error, () => false));
  if (!gone) delete root.leaving;
}
