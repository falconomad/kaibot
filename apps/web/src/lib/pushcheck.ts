// W6-23 (#1585): notifications must not stop without a word. The browser can replace or drop this device's push
// subscription (a new endpoint, cleared site data, the Home Screen app removed and added again). The database then
// keeps an old endpoint that the sender soon marks gone, and nothing told the owner.
// - This device remembers that notifications were turned on here, and with which settings (localStorage, PUSH_KEY;
//   written by the Settings card, removed when they are turned off here and at sign-out).
// - At start (signed in as the owner, after the first screen) and whenever the service worker reports a changed
//   subscription (`pushsubscriptionchange`, pwa/sw.ts), the app compares the device's current subscription with the
//   database and sends a new one with kb_notify_subscribe when it differs. When it cannot (no subscription and none can
//   be made without a tap, or permission withdrawn), Settings says "Notifications are off on this device".
// - R25-APP-2: quiet hours follow the device's own clock. When its time zone is no longer the one the database has, the
//   settings that stand there are sent again with the new zone: at start, and when an app that stayed open comes to the front.
// Lazy: not in the first load (main.tsx imports it when idle). `decide` is pure: unit-tested in pushcheck.test.ts.
import { api, type NotifyDevice } from "./api";
import { CATEGORIES, OFF_REMOVED, deviceZone, keyBytes, pickKey, APP_VAPID_KEY, subscriptionParts } from "./push";

export const PUSH_KEY = "kb.push.device";
export const PUSH_OFF_KEY = "kb.push.off";

/** What this device turned on, as it was saved. */
export interface Remembered { endpoint: string; device: string; categories: string[]; quietFrom: string | null; quietUntil: string | null;
  /** taken off the list of devices: nothing is sent again from here until she turns them on here (R4-APP-2) */ removed?: boolean }

/** The kinds there were before this device wrote down which kinds it was asked about (#1622). */
const FIRST_KINDS: string[] = ["plan", "reminder", "order", "summary", "safety"];

export function remember(r: Remembered): void {
  try { localStorage.setItem(PUSH_KEY, JSON.stringify({ ...r, asked: CATEGORIES.map((c) => c.id) })); localStorage.removeItem(PUSH_OFF_KEY); } catch { /* storage blocked: nothing to remember */ }
}
export function forget(): void {
  try { localStorage.removeItem(PUSH_KEY); localStorage.removeItem(PUSH_OFF_KEY); } catch { /* storage blocked */ }
}
export function remembered(): Remembered | null {
  try {
    const r = JSON.parse(localStorage.getItem(PUSH_KEY) ?? "null") as (Remembered & { asked?: string[] }) | null;
    if (!r || typeof r.endpoint !== "string" || !Array.isArray(r.categories)) return null;
    // #1622: a kind added since these settings were saved is on, as in the database (0101); one she turned off stays off.
    // Without this, a replaced subscription would be sent with the old list and drop the new kind without a word.
    const { asked, ...mem } = r;
    const known = Array.isArray(asked) ? asked : FIRST_KINDS;
    return { ...mem, categories: [...r.categories, ...CATEGORIES.map((c) => c.id).filter((k) => !known.includes(k) && !r.categories.includes(k))] };
  } catch { return null; }
}
/** Why notifications stopped on this device, as the last check found it (null: they did not, or never were on). */
export function offReason(): string | null {
  try { return localStorage.getItem(PUSH_OFF_KEY); } catch { return null; }
}
function setOff(why: string | null) {
  try { if (why) localStorage.setItem(PUSH_OFF_KEY, why); else localStorage.removeItem(PUSH_OFF_KEY); } catch { /* storage blocked */ }
}

export type Decision = { kind: "none" } | { kind: "ok" } | { kind: "zone"; row: NotifyDevice } | { kind: "resend"; endpoint: string } | { kind: "resubscribe"; drop?: boolean } | { kind: "off"; why: string };

export const OFF_BLOCKED = "notifications are blocked for this app in the phone's settings";
export const OFF_DROPPED = "the phone ended this device's subscription";

/** What to do, from what this device remembers, the permission, the current subscription and the database's rows. */
export function decide(o: { remembered: Remembered | null; permission: string; endpoint: string | null; devices: NotifyDevice[] | null; /** this device's time zone now */ zone?: string }): Decision {
  if (!o.remembered) return { kind: "none" };
  if (o.permission === "denied") return { kind: "off", why: OFF_BLOCKED };
  if (!o.endpoint && o.permission !== "granted") return { kind: "off", why: OFF_DROPPED };
  // R4-APP-2: a row only ever goes when somebody removes the device (one the push service gave up stays, inactive)
  if (o.devices && !o.devices.some((d) => d.endpoint === o.remembered!.endpoint || d.endpoint === o.endpoint)) return { kind: "off", why: OFF_REMOVED };
  if (!o.endpoint) return { kind: "resubscribe" };
  if (o.devices === null) return { kind: "ok" }; // the database's state is not known (0074 missing): nothing to compare
  const row = o.devices.find((d) => d.endpoint === o.endpoint);
  if (row?.active) return o.zone && row.tz && row.tz !== o.zone ? { kind: "zone", row } : { kind: "ok" };
  // the sender marked this endpoint gone: the push service no longer takes it, so a new subscription is needed
  if (row) return o.permission === "granted" ? { kind: "resubscribe", drop: true } : { kind: "off", why: OFF_DROPPED };
  return { kind: "resend", endpoint: o.endpoint };
}

type Reg = { pushManager: { getSubscription(): Promise<PushSubscription | null>; subscribe(o: PushSubscriptionOptionsInit): Promise<PushSubscription> } };

/** Run the check once. Never throws: a failure leaves things as they were. Returns what it decided (for tests). */
export async function checkPush(): Promise<Decision["kind"] | "error"> {
  try {
    const mem = remembered();
    if (!mem || typeof navigator === "undefined" || !navigator.serviceWorker || typeof Notification === "undefined") return "none";
    if (mem.removed) return "off";
    const reg = (await navigator.serviceWorker.ready) as unknown as Reg;
    let sub = await reg.pushManager.getSubscription();
    const status = await api.notifyStatus(sub?.endpoint ?? null);
    const d = decide({ remembered: mem, permission: Notification.permission, endpoint: sub?.endpoint ?? null, devices: status?.devices ?? null, zone: deviceZone() });
    if (d.kind === "zone" && sub) {
      if (JSON.stringify(remembered()) !== JSON.stringify(mem)) return "none"; // turned off or saved here meanwhile
      if (await api.notifySubscribe({ channel: "webpush", ...subscriptionParts(sub), device: mem.device, categories: d.row.categories,
        quietFrom: d.row.quiet_from, quietUntil: d.row.quiet_until, tz: deviceZone() }) === null) return "error";
    }
    if (d.kind === "resubscribe") {
      // permission is still granted: a new subscription needs no prompt in most browsers; where one is refused
      // without a tap (iOS), Settings says notifications are off and offers the button
      const key = pickKey(APP_VAPID_KEY, status?.vapid_public ?? null).key;
      if (d.drop && sub) { try { await sub.unsubscribe(); } catch { /* replaced below anyway */ } }
      try { sub = key ? await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) as BufferSource }) : null; } catch { sub = null; }
      if (!sub) { setOff(OFF_DROPPED); return "off"; }
    }
    if (d.kind === "off" && d.why === OFF_REMOVED) {
      if (remembered()?.endpoint !== mem.endpoint) return "none"; // turned off or on here meanwhile
      remember({ ...mem, removed: true });
      await sub?.unsubscribe().catch(() => false);
    }
    if (d.kind === "off") { setOff(d.why); return "off"; }
    if ((d.kind === "resend" || d.kind === "resubscribe") && sub) {
      const saved = await api.notifySubscribe({ channel: "webpush", ...subscriptionParts(sub), device: mem.device, categories: mem.categories,
        quietFrom: mem.quietFrom, quietUntil: mem.quietUntil, tz: deviceZone() });
      if (saved === null) return "error";
      // the old endpoint is no longer this device's: take it off the list so the sender stops trying it
      if (mem.endpoint !== sub.endpoint) void api.notifyUnsubscribe(mem.endpoint).catch(() => null);
      remember({ ...mem, endpoint: sub.endpoint });
      return d.kind;
    }
    setOff(null);
    return d.kind;
  } catch { return "error"; }
}

let started = false;
/** The time zone of the last check that got its answer (or is on its way). */
let checked: string | null = null;
async function check() {
  const zone = checked = deviceZone();
  if (await checkPush() === "error" && checked === zone) checked = null;
}
/** Once per page: check now, and again when the service worker says the subscription changed, or when the page comes to the
 *  front in another time zone than at the last check, or after one that failed. Any other time it comes to the front asks nothing. */
export function startPushCheck(): void {
  if (started) return;
  started = true;
  void check();
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && deviceZone() !== checked) void check(); });
  try {
    navigator.serviceWorker?.addEventListener("message", (e: MessageEvent) => {
      if ((e.data as { type?: string } | null)?.type === "kb-push-changed") void checkPush();
    });
  } catch { /* no service worker here */ }
}

/** W6-31 (#1599): at sign-out, this device stops getting notifications: its row is taken off the database (while the
 *  session still allows it) and the browser's subscription is ended. Never blocks the sign-out on a failure. */
export async function pushSignOut(): Promise<void> {
  try {
    const reg = typeof navigator !== "undefined" && navigator.serviceWorker ? ((await Promise.race([navigator.serviceWorker.ready,
      new Promise((r) => setTimeout(() => r(null), 2000))])) as Reg | null) : null;
    const sub = reg ? await reg.pushManager.getSubscription() : null;
    const endpoint = sub?.endpoint ?? remembered()?.endpoint ?? null;
    if (endpoint) await Promise.race([api.notifyUnsubscribe(endpoint).catch(() => null), new Promise((r) => setTimeout(r, 3000))]);
    await sub?.unsubscribe().catch(() => false);
  } catch { /* sign out anyway */ }
  forget();
}
