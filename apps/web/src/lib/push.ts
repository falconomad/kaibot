// Push notifications on this device (migration 0074, #1233; docs/ops/notifications.md). Standard Web Push with VAPID:
// the browser's own Push API, no SDK. This file asks the browser for a subscription (only from a tap: iOS requires
// it), and hands it to the database (kb_notify_subscribe). The sender is the Edge Function notify-send; its public
// key comes from the database (kb_notify_status), so nothing has to be set in Vercel. Nothing is decided by a
// notification, and no safety rule depends on one arriving.
import { NAME } from "../brand/brand";
import { isStandalone, platform } from "../pwa/install";

/** The kinds, in the order Settings lists them. All on by default: the owner asked for every buy and sale. `rule_test`
 *  (#1622) came with migration 0101, which also turned it on for the devices already there. */
export const CATEGORIES = [
  { id: "plan", label: `The plan, as soon as ${NAME} has decided`, hint: "Plan for Wed 16 Dec, 21:50 (15:50 ET): sell 2 (PFE, BIIB), buy 3 (COST, …)" },
  { id: "reminder", label: "10 minutes before the orders go out", hint: "Orders go out in 10 minutes: 2 sells, 3 buys" },
  { id: "order", label: "Each order: bought, sold, or not filled and why", hint: "Bought 6 COST at $912.40 · Sold 140 PFE at $28.38 · ▼ −$17.35" },
  { id: "summary", label: "When all orders of a send are done", hint: "Orders done: 2 sold, 3 bought, all filled" },
  { id: "rule_test", label: "When the test of a rule you made is done", hint: "Your rule's test is in: “Calm momentum” did not pass its test" },
  { id: "safety", label: `Safety: a halt, a last-resort stop, a sale not sent, ${NAME} not running`, hint: "Always comes, also in quiet hours" },
] as const;
export type Category = (typeof CATEGORIES)[number]["id"];
export const DEFAULT_CATEGORIES: Category[] = CATEGORIES.map((c) => c.id);
/** The settings screen says it plainly: a large send means many notifications (up to 54 orders on a Wednesday). */
export const MANY_ORDERS = "A large send means many notifications: up to one per order, so as many as 54 on a Wednesday. Turn off \"Each order\" and keep the summary if that is too many.";

export type PushSupport = "ok" | "add-to-home-screen" | "unsupported";
type Env = { navigator: { userAgent: string; maxTouchPoints?: number; serviceWorker?: unknown; standalone?: boolean }; PushManager?: unknown;
  Notification?: unknown; matchMedia?: (q: string) => { matches: boolean } };
/** Whether this device can get notifications from the app now. An iPhone or iPad only can from the Home Screen app
 *  (iOS 16.4 or later; in Safari itself there is no PushManager). */
export function pushSupport(w: Env = window as unknown as Env): PushSupport {
  const ios = platform(w.navigator.userAgent, w.navigator.maxTouchPoints ?? 0) === "ios";
  const has = !!(w.navigator.serviceWorker && w.PushManager && w.Notification);
  if (ios && (!isStandalone(w as never) || !has)) return "add-to-home-screen";
  return has ? "ok" : "unsupported";
}

/** The iOS version from the user agent (null: not an iPhone or iPad, or not readable). Web push needs 16.4. */
export function iosVersion(ua: string): number | null {
  const m = /OS (\d+)[_.](\d+)/.exec(ua);
  return /iPhone|iPad|iPod/.test(ua) && m ? Number(m[1]) + Number(m[2]) / 100 : null;
}

/** The app's VAPID public key (VITE_VAPID_PUBLIC_KEY in Vercel; the sender's VAPID_PUBLIC_KEY is the same value). */
export const APP_VAPID_KEY: string | null = ((import.meta.env.VITE_VAPID_PUBLIC_KEY as string | undefined) ?? "").trim() || null;

/** The key to subscribe with: the app's own, else the one the sender last reported (kb_notify_status). When both are
 *  known and differ, no subscription made here could ever receive a notification: say so instead of subscribing. */
export function pickKey(app: string | null, sender: string | null): { key: string | null; mismatch: boolean } {
  if (app && sender && app !== sender) return { key: null, mismatch: true };
  return { key: app ?? sender, mismatch: false };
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

/** A short name for this device, for the list in Settings ("iPhone", "Android phone", "This computer"). */
export function deviceName(ua: string, touch = 0): string {
  const p = platform(ua, touch);
  return p === "ios" ? (/iPad/.test(ua) || /Macintosh/.test(ua) ? "iPad" : "iPhone") : p === "android" ? "Android phone" : "This computer";
}

/** The phone's own time zone, for its quiet hours. */
export function deviceZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "Europe/Berlin"; } catch { return "Europe/Berlin"; }
}

/** X7-3 (#1673): the push services browsers really use, by the host of a subscription's endpoint. A device whose
 *  endpoint is anywhere else was not made by a browser: Settings flags it and offers to remove it. (The database and the
 *  sender should refuse such endpoints too: a backend hand-off, see the PR.) */
export const PUSH_SERVICES: { name: string; host: RegExp }[] = [
  { name: "Apple", host: /^([a-z0-9-]+\.)*push\.apple\.com$/ },
  { name: "Google", host: /^(fcm\.googleapis\.com|android\.googleapis\.com)$/ },
  { name: "Mozilla", host: /^updates\.push\.services\.mozilla\.com$/ },
  { name: "Microsoft", host: /^([a-z0-9-]+\.)*notify\.windows\.com$/ },
];

/** Which push service a device's notifications go through: a known one by name, else the host it names (unknown). */
export function pushService(endpoint: string, channel: "webpush" | "expo"): { name: string; known: boolean } {
  if (channel === "expo") return /^ExponentPushToken\[[^\]]{1,200}\]$/.test(endpoint) ? { name: "Expo (the app)", known: true } : { name: "an unknown service", known: false };
  let host = "";
  try { const u = new URL(endpoint); if (u.protocol === "https:") host = u.hostname.toLowerCase(); } catch { /* not a URL */ }
  const hit = PUSH_SERVICES.find((s) => s.host.test(host));
  return hit ? { name: hit.name, known: true } : { name: host ? `an unknown service (${host.slice(0, 60)})` : "an unknown service", known: false };
}
