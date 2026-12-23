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
/** The browser says so itself, and its word is final: the query library can miss the connection's return and stay "offline",
 *  and a sale must never be refused for that. Only where there is no `navigator.onLine`, as in the phone app, the library is
 *  asked (apps/mobile/src/net.ts tells it). */
export const offlineNow = () => typeof navigator !== "undefined" && typeof navigator.onLine === "boolean" ? !navigator.onLine : !onlineManager.isOnline();
