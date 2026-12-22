import { onlineManager } from "@tanstack/react-query";
import type { Session } from "./supa";

/** The session as this device keeps it, asked of nobody. Without a connection the sign-in library first tries to renew an
 *  hour-old one (up to 30 s) and then answers "none", though nobody signed out: the last visit's figures need only to know
 *  whose they are. Every request still carries what the library says. */
export function keptSession(): Session | null {
  try {
    const key = Object.keys(localStorage).find((k) => /^sb-.+-auth-token$/.test(k));
    const s = JSON.parse((key && localStorage.getItem(key)) || "null") as Session | null;
    return s?.access_token && s.user?.id ? s : null;
  } catch { return null; }
}
/** The browser says so itself; the phone app through the query library (apps/mobile/src/net.ts). */
export const offlineNow = () => (typeof navigator !== "undefined" && navigator.onLine === false) || !onlineManager.isOnline();
