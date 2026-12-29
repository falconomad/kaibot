// What a notification is about and who carries it: pure, so the phone app (apps/mobile) shows the same kinds and words.
import { NAME } from "../brand/brand";

/** The kinds, in the order Settings lists them. All on by default: the owner asked for every buy and sale. `rule_test`
 *  (#1622) came with migration 0101, which also turned it on for the devices already there. */
export const CATEGORIES = [
  { id: "plan", label: `The plan, as soon as ${NAME} has decided`, hint: "Plan for Wed 16 Dec, 21:50 (15:50 ET): sell 2 (PFE, BIIB), buy 3 (COST, …)" },
  { id: "reminder", label: "10 minutes before the orders go out", hint: "Orders go out in 10 minutes: 2 sells, 3 buys" },
  { id: "order", label: "Each order: bought, sold, or not filled and why", hint: "Bought 6 COST at $912.40 · Sold 140 PFE at $28.38 · ▼ −$17.35" },
  { id: "summary", label: "When all orders of a send are done", hint: "Orders done: 2 sold, 3 bought, all filled" },
  { id: "rule_test", label: "When the test of a rule you made is done", hint: "Your rule's test is in: “Calm momentum”, version 1: it beat the S&P 500 on past prices" },
  { id: "safety", label: `Safety: a halt, a last-resort stop, a sale not sent, ${NAME} not running`, hint: "While this is on, what is urgent also comes in quiet hours. A failed fetch, backup or nightly job waits until they end." },
] as const;
export const PUSH_NOT_SET_UP = "Not set up yet: the database update for notifications (migration 0074) is not applied. Nothing to do on this phone; check again later.";
export const PUSH_NOTE = "A notification only tells you what happened and opens the right page; nothing is decided from it, and no safety rule depends on one arriving. Amounts and tickers show on the lock screen.";
/** What became of a notification, as the sender reports it. */
export const SENT_WORDS = { sent: "delivered to the push service", pending: "waiting", sending: "sending", failed: "failed", gone: "device gone", dry_run: "trial only", expired: "dropped (too late)" } as Record<string, string>;
export const PUSH_DRY_RUN = "Trial mode: notifications are written down but not sent (a test is still sent).";
export const QUIET_NOTE = "Your time. What comes in quiet hours waits until they end; a reminder that would be late is dropped.";
/** Quiet hours hold every kind but safety, and a kind that is off comes at no hour (kaibot.notify_emit, 0112). */
export const quietLabel = (cats: readonly string[]) => (cats.includes("safety") ? "Quiet hours (urgent safety messages still come)" : "Quiet hours");
/** Why these quiet hours would not be kept as set: a time that is not one, or the same twice (the database has none then). */
export const quietProblem = (quiet: boolean, from: string, until: string): string | null => (!quiet ? null
  : ![from, until].every((t) => /^([01]\d|2[0-3]):[0-5]\d$/.test(t)) ? "Write a time as 22:00." : from === until ? "Choose two different times." : null);
/** What Save did: with every kind off the device stays on the list and gets nothing. */
export const savedWords = (cats: readonly string[]) => (cats.length ? "Saved." : "Saved. Every kind is off: only a rule with “Tell me when it trades” still sends its message.");
export type Category = (typeof CATEGORIES)[number]["id"];
export const DEFAULT_CATEGORIES: Category[] = CATEGORIES.map((c) => c.id);
/** The settings screen says it plainly: a large send means many notifications (up to 54 orders in one day). */
export const MANY_ORDERS = "A large send means many notifications: up to one per order, so as many as 54 in one day. Turn off \"Each order\" and keep the summary if that is too many.";

/** Why a device is off that was taken off the list on another one: it stays off until notifications are turned on there again (R4-APP-2). */
export const OFF_REMOVED = "this device was taken off the list of devices";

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
