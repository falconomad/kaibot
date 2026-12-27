// Notifications of the native app (#1397, #1410): the app only registers this phone's address; the sender is the
// database's (docs/ops/notifications.md). Nothing is decided by a notification and no safety rule depends on one.
//
// Where it works for free (decision 29, section 5): Android, in the installed app (the APK) with a free Firebase project.
// Not in Expo Go, and not on an iPhone: Apple delivers to a native app only for a paid developer account, so there the web
// app on the Home Screen gets them. `where()` says which, and nothing of the notification package is even loaded where it
// cannot work.
import Constants, { ExecutionEnvironment } from "expo-constants";
import { DEFAULT_CATEGORIES, deviceZone } from "@kaibot/shared/pushkinds";
import type { NotifyDevice } from "../../web/src/lib/api";
import { AppState } from "react-native";
import { android } from "./ui/platform";
import { api } from "./webapi";

export type Where = "ok" | "iphone" | "expo-go" | "no-project";
const projectId = (): string | null => {
  const id = (Constants.expoConfig?.extra as { eas?: { projectId?: string } } | undefined)?.eas?.projectId ?? Constants.easConfig?.projectId;
  return typeof id === "string" && id ? id : null;
};
export const where = (): Where => (!android ? "iphone" : Constants.executionEnvironment === ExecutionEnvironment.StoreClient ? "expo-go" : projectId() ? "ok" : "no-project");

type Module = typeof import("expo-notifications");
// eslint-disable-next-line @typescript-eslint/no-require-imports
const load = (): Module | null => (where() === "ok" ? (require("expo-notifications") as Module) : null);

/** What this phone turned on (the web's key and shape, lib/pushcheck.ts); `kb.` keys go at sign-out. */
const KEY = "kb.push.device";
export interface Prefs { categories: string[]; quietFrom: string | null; quietUntil: string | null }
/** `removed`: taken off the list of devices; nothing is sent again from here until she turns them on here (R4-APP-2). */
export type Saved = Prefs & { endpoint: string; removed?: boolean };
export function saved(): Saved | null {
  try { const r = JSON.parse(localStorage.getItem(KEY) ?? "null") as Saved | null; return r && typeof r.endpoint === "string" && Array.isArray(r.categories) ? r : null; } catch { return null; }
}
const keep = (s: Saved | null) => { try { if (s) localStorage.setItem(KEY, JSON.stringify(s)); else localStorage.removeItem(KEY); } catch { /* the database still has it */ } };

export const DEVICE = "Android phone";
/** The channel's name is what Android's own settings show. */
async function token(n: Module): Promise<string> {
  await n.setNotificationChannelAsync("default", { name: "kaibo", importance: n.AndroidImportance.MAX });
  return (await n.getExpoPushTokenAsync({ projectId: projectId()! })).data;
}
const subscribe = (endpoint: string, p: Prefs) => api.notifySubscribe({ channel: "expo", endpoint, p256dh: null, auth: null, device: DEVICE,
  categories: p.categories, quietFrom: p.quietFrom, quietUntil: p.quietUntil, tz: deviceZone() });

export type Turned = { ok: true; endpoint: string } | { ok: false; why: "denied" | "not-set-up" | "failed"; message?: string };
/** From a tap only: asks the phone, gets its address, hands it to the database. */
export async function turnOn(p: Prefs = { categories: [...DEFAULT_CATEGORIES], quietFrom: null, quietUntil: null }): Promise<Turned> {
  const n = load();
  if (!n) return { ok: false, why: "failed" };
  try {
    if ((await n.requestPermissionsAsync()).status !== "granted") return { ok: false, why: "denied" };
    const endpoint = await token(n);
    if ((await subscribe(endpoint, p)) === null) return { ok: false, why: "not-set-up" };
    keep({ endpoint, ...p });
    return { ok: true, endpoint };
  } catch (e) { return { ok: false, why: "failed", message: e instanceof Error ? e.message : String(e) }; }
}
export async function save(p: Prefs): Promise<void> {
  const s = saved();
  if (!s) return;
  await subscribe(s.endpoint, p);
  keep({ endpoint: s.endpoint, ...p });
}
export async function turnOff(): Promise<void> {
  const s = saved();
  if (s) await api.notifyUnsubscribe(s.endpoint);
  keep(null);
}
/** At sign-out, while the session still allows it: this phone's address leaves the database. Never holds the sign-out up. */
export async function leave(): Promise<void> {
  const s = saved();
  if (s) await Promise.race([api.notifyUnsubscribe(s.endpoint).catch(() => null), new Promise((r) => setTimeout(r, 3000))]);
  keep(null);
}
/** At start: notifications must not stop without a word. If the database no longer has this phone's address as active, or
 *  the phone got a new one, it is sent again with the same choices. Never asks the owner for anything. A phone that is not on the
 *  list at all was removed there (R4-APP-2: a row only ever goes by a removal): it stays off, and Settings says so.
 *  R25-APP-2: with another time zone than the database has, what stands there is sent again with this one: quiet hours are her time. */
export async function recheck(): Promise<"none" | "ok" | "sent" | "off" | "error"> {
  const s = saved(), n = s && load();
  if (!s || !n) return "none";
  try {
    if ((await n.getPermissionsAsync()).status !== "granted") return "off";
    if (s.removed) return "off";
    const now = await token(n), st = await api.notifyStatus(now), devices: NotifyDevice[] = st?.devices ?? [];
    if (st && !devices.some((d) => d.endpoint === s.endpoint || d.endpoint === now)) {
      if (saved()?.endpoint !== s.endpoint) return "none"; // turned off or on here meanwhile
      keep({ ...s, removed: true });
      return "off";
    }
    const row = devices.find((d) => d.endpoint === now && d.active);
    if (now === s.endpoint && row) {
      if (!row.tz || row.tz === deviceZone()) return "ok";
      if (JSON.stringify(saved()) !== JSON.stringify(s)) return "none"; // turned off or saved here meanwhile
      return (await subscribe(now, { categories: row.categories, quietFrom: row.quiet_from, quietUntil: row.quiet_until })) === null ? "error" : "sent";
    }
    if ((await subscribe(now, s)) === null) return "error";
    if (now !== s.endpoint) void api.notifyUnsubscribe(s.endpoint).catch(() => null);
    keep({ ...s, endpoint: now });
    return "sent";
  } catch { return "error"; }
}

/** The check at start, and again when the app comes to the front in another time zone than at the last check, or after one that
 *  failed (it stays open for days). Any other time it comes to the front asks nothing. Returns how to stop. */
export function startCheck(): () => void {
  let checked: string | null = null;
  const check = async () => { const zone = checked = deviceZone(); if (await recheck() === "error" && checked === zone) checked = null; };
  void check();
  const s = AppState.addEventListener("change", (x) => { if (x === "active" && deviceZone() !== checked) void check(); });
  return () => s.remove();
}

/** The page a notification opens: a plain address inside the app, or Home. Never another site, whatever it carries. */
export function pageOf(data: unknown): string {
  const u = (data as { url?: unknown } | null | undefined)?.url;
  return typeof u === "string" && /^\/(?![/\\])[A-Za-z0-9/_?=&.%#-]*$/.test(u) ? u : "/";
}
/** Taps on a notification, the one that started the app included. Returns how to stop listening. */
export function onTap(go: (page: string) => void): () => void {
  const n = load();
  if (!n) return () => {};
  n.setNotificationHandler({ handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false }) });
  const open = (r: { notification: { request: { content: { data?: unknown } } } }) => { go(pageOf(r.notification.request.content.data)); n.clearLastNotificationResponse(); };
  const first = n.getLastNotificationResponse();
  if (first) open(first);
  const sub = n.addNotificationResponseReceivedListener(open);
  return () => sub.remove();
}
