// W6-31 (#1599): signing out also stops this device's notifications. S7-26 (#1659) left one Sign out per screen size
// (More's on phones, the account menu's from 761 px); both come here so neither forgets the notifications.
// pushcheck loads only when someone signs out (first-load budget).
import { supa } from "./api";

export function signOutHere(): Promise<unknown> {
  return import("./pushcheck").then((m) => m.pushSignOut()).catch(() => null).finally(() => supa.auth.signOut());
}
