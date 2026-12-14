// Web push on this device (decision 28, #1233): standard Web Push with VAPID keys; the sender is one Supabase Edge
// Function (Backend-quant). This file only asks the browser for a subscription, from a tap, and hands it to the
// database (kb_push_subscribe). Nothing is decided by a notification, and no safety rule depends on one arriving.
import { isStandalone, platform } from "../pwa/install";

/** The kinds, in the order Settings lists them, with the record's proposal of which are on by default. */
export const PUSH_KINDS = [
  { kind: "halt", label: "A halt: new buys stopped", on: true },
  { kind: "books_differ", label: "Its books and the broker's differ", on: true },
  { kind: "engine_offline", label: "The engine is not running in market hours", on: true },
  { kind: "missed_send", label: "The day's orders were not sent", on: true },
  { kind: "fill", label: "A buy or a sale filled", on: false },
  { kind: "daily_note", label: "The daily note is ready", on: false },
] as const;
export const DEFAULT_KINDS: string[] = PUSH_KINDS.filter((k) => k.on).map((k) => k.kind);

/** The public half of the VAPID key pair, set in Vercel by the owner (decision 28, section 5). Empty: not set up. */
export const VAPID_KEY = (import.meta.env.VITE_VAPID_PUBLIC_KEY as string | undefined)?.trim() ?? "";

export type PushSupport = "ok" | "add-to-home-screen" | "unsupported";
type Env = { navigator: { userAgent: string; maxTouchPoints?: number; serviceWorker?: unknown; standalone?: boolean }; PushManager?: unknown;
  Notification?: unknown; matchMedia?: (q: string) => { matches: boolean } };
/** Whether this device can get notifications from the app now. An iPhone or iPad only can from the home-screen app. */
export function pushSupport(w: Env = window as unknown as Env): PushSupport {
  const ios = platform(w.navigator.userAgent, w.navigator.maxTouchPoints ?? 0) === "ios";
  if (ios && !isStandalone(w as never)) return "add-to-home-screen";
  return w.navigator.serviceWorker && w.PushManager && w.Notification ? "ok" : "unsupported";
}

/** The VAPID public key (URL-safe base64) as the bytes PushManager.subscribe wants. */
export function keyBytes(b64: string): Uint8Array {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

/** A subscription's parts as the database stores them. */
export function subscriptionParts(sub: { endpoint: string; toJSON(): { keys?: { p256dh?: string; auth?: string } } }) {
  const k = sub.toJSON().keys ?? {};
  if (!sub.endpoint.startsWith("https://") || !k.p256dh || !k.auth) throw new Error("The browser gave an incomplete subscription.");
  return { endpoint: sub.endpoint, p256dh: k.p256dh, auth: k.auth };
}

/** A short name for this device, for the list in Settings ("iPhone", "Android", "This computer"). */
export function deviceName(ua: string, touch = 0): string {
  const p = platform(ua, touch);
  return p === "ios" ? (/iPad/.test(ua) || /Macintosh/.test(ua) ? "iPad" : "iPhone") : p === "android" ? "Android phone" : "This computer";
}
