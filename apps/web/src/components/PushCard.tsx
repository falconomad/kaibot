// Settings > This device > Notifications (migration 0074, #1233; docs/ops/notifications.md). Push notifications for
// the plan, the reminder, every order, the summary and safety, on this device. Off until the owner turns them on here,
// from a tap (the browser asks for permission only then; on an iPhone only in the Home Screen app, iOS 16.4 or later).
// Lazy: nothing of it is in the first load. Lane web2 built the first card here (#1379); lane notify (#1400) rebuilt it
// on the database and sender of migration 0074.
import { CardHead } from "./Tiles";
import { useEffect, useId, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import type { NotifyDevice } from "../lib/api";
import { NAME } from "../brand/brand";
import { clock, dateWord } from "../lib/fmt";
import { CATEGORIES, DEFAULT_CATEGORIES, MANY_ORDERS, deviceName, deviceZone, iosVersion, keyBytes, pickKey, pushService, pushSupport, subscriptionParts, APP_VAPID_KEY } from "../lib/push";
import { installSteps } from "../pwa/install";
import { forget, offReason, remember, remembered } from "../lib/pushcheck";
import { said } from "../lib/writes";

export const PUSH_NOT_SET_UP = "Not set up yet: the database update for notifications (migration 0074) is not applied. Nothing to do on this phone; check again later.";
export const PUSH_NO_SENDER = "Almost ready: the notification sender has not run yet. Check again in a few minutes.";
export const PUSH_KEY_MISMATCH = "Not ready: the app and the notification sender use different keys, so this device could not receive anything. Nothing to do on this phone; it is being fixed.";
export const PUSH_HOME_SCREEN = `On an iPhone, notifications work only in the ${NAME} app on the Home Screen (iOS 16.4 or later), not in Safari. Add it to the Home Screen, open it from the icon, sign in, and turn them on here.`;
export const PUSH_OLD_IOS = "This iPhone needs iOS 16.4 or later for notifications (Settings > General > Software Update).";
export const PUSH_UNSUPPORTED = "This browser can't receive notifications.";
export const PUSH_DENIED = `Notifications are blocked for this app. On an iPhone: Settings > Notifications > ${NAME} > Allow Notifications. In a browser: the site's settings. Then come back here.`;
export const PUSH_NOTE = "A notification only tells you what happened and opens the right page; nothing is decided from it, and no safety rule depends on one arriving. Amounts and tickers show on the lock screen.";

type Reg = { pushManager: { getSubscription(): Promise<PushSubscription | null>; subscribe(o: PushSubscriptionOptionsInit): Promise<PushSubscription> } };
const registration = async (): Promise<Reg | null> => (typeof navigator !== "undefined" && navigator.serviceWorker ? (await navigator.serviceWorker.ready) as unknown as Reg : null);

function when(iso: string): string {
  return `${dateWord(iso)}, ${clock(iso)}`;
}

export function PushCard() {
  const qc = useQueryClient();
  const support = pushSupport();
  const [mine, setMine] = useState<string | null | undefined>(undefined);  // this device's endpoint; null: not subscribed
  const status = useQuery({ queryKey: ["notify-status", mine ?? null], queryFn: () => api.notifyStatus(mine ?? null), enabled: support !== "add-to-home-screen", retry: false });
  const [cats, setCats] = useState<string[]>(DEFAULT_CATEGORIES);
  const [quiet, setQuiet] = useState(false);
  const [from, setFrom] = useState("22:00");
  const [until, setUntil] = useState("07:00");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);
  const id = useId();

  useEffect(() => {
    if (support !== "ok") { setMine(null); return; }
    let live = true;
    void registration().then((r) => r?.pushManager.getSubscription()).then((s) => { if (live) setMine(s?.endpoint ?? null); }, () => { if (live) setMine(null); });
    return () => { live = false; };
  }, [support]);
  const row: NotifyDevice | undefined = status.data?.devices.find((d) => d.endpoint === mine && d.active);
  useEffect(() => {
    if (!row) return;
    setCats(row.categories);
    setQuiet(!!(row.quiet_from && row.quiet_until));
    if (row.quiet_from) setFrom(row.quiet_from);
    if (row.quiet_until) setUntil(row.quiet_until);
  }, [row?.endpoint]);

  const section = (body: React.ReactNode) => (
    <section className="card ti-card tn-violet" aria-labelledby={`${id}-h`} data-state="push">
      <CardHead icon="bell" id={`${id}-h`}>Notifications</CardHead>
      {body}
    </section>
  );
  const ua = typeof navigator !== "undefined" ? navigator.userAgent : "";
  const ios = iosVersion(ua);
  if (ios !== null && ios < 16.04) return section(<p className="muted" style={{ marginBottom: 0 }}>{PUSH_OLD_IOS}</p>);
  if (support === "add-to-home-screen") return section(<>
    <p style={{ marginTop: 0 }}>{PUSH_HOME_SCREEN}</p>
    <ol className="sheet-list">{installSteps("ios").map((s) => <li key={s}>{s}</li>)}</ol>
  </>);
  if (status.isLoading || mine === undefined) return section(<p className="muted" style={{ marginBottom: 0 }}>Checking…</p>);
  if (status.isError) return section(<p className="loss" role="alert" style={{ marginBottom: 0 }}>Couldn't read the notification settings: {(status.error as Error).message}</p>);
  if (status.data === null || status.data === undefined) return section(<p className="muted" style={{ marginBottom: 0 }} data-note="push-not-set-up">{PUSH_NOT_SET_UP}</p>);
  const picked = pickKey(APP_VAPID_KEY, status.data.vapid_public);
  if (picked.mismatch) return section(<p className="loss" role="alert" style={{ marginBottom: 0 }} data-note="push-key-mismatch">{PUSH_KEY_MISMATCH}</p>);
  const key = picked.key;
  if (!key) return section(<p className="muted" style={{ marginBottom: 0 }} data-note="push-no-sender">{PUSH_NO_SENDER}</p>);
  // the database's state first (as lane web2's card): until it is set up no device can get a notification
  if (support === "unsupported") return section(<p className="muted" style={{ marginBottom: 0 }}>{PUSH_UNSUPPORTED}</p>);
  const denied = typeof Notification !== "undefined" && Notification.permission === "denied";
  const settings = () => ({ categories: cats, quietFrom: quiet ? from : null, quietUntil: quiet ? until : null, tz: deviceZone() });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["notify-status"] });

  async function turnOn() {
    setBusy(true); setMsg(null);
    try {
      // asked from this tap (iOS shows the prompt only then, and only in the Home Screen app)
      if (await Notification.requestPermission() !== "granted") { setMsg({ text: PUSH_DENIED, ok: false }); return; }
      const r = await registration();
      if (!r) throw new Error(PUSH_UNSUPPORTED);
      let sub = await r.pushManager.getSubscription();
      if (sub && sub.options?.applicationServerKey && btoa(String.fromCharCode(...new Uint8Array(sub.options.applicationServerKey))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") !== key) {
        await sub.unsubscribe();  // made with another key: it would never receive ours
        sub = null;
      }
      sub ??= await r.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key!) as BufferSource });
      const device = deviceName(navigator.userAgent, navigator.maxTouchPoints), set = settings();
      const saved = await api.notifySubscribe({ channel: "webpush", ...subscriptionParts(sub), device, ...set });
      if (saved === null) { setMsg({ text: PUSH_NOT_SET_UP, ok: false }); return; }
      remember({ endpoint: sub.endpoint, device, categories: set.categories, quietFrom: set.quietFrom, quietUntil: set.quietUntil });
      setMine(sub.endpoint);
      setMsg({ text: "Notifications are on for this device. Send a test to see one arrive.", ok: true });
      refresh();
    } catch (e) { setMsg({ text: said(e, `Couldn't turn notifications on: ${(e as Error).message}`), ok: false }); }
    finally { setBusy(false); }
  }
  async function save() {
    if (!mine) return;
    setBusy(true); setMsg(null);
    try {
      const sub = await (await registration())?.pushManager.getSubscription();
      if (!sub) { setMine(null); return; }
      const device = row?.device ?? deviceName(navigator.userAgent, navigator.maxTouchPoints), set = settings();
      await api.notifySubscribe({ channel: "webpush", ...subscriptionParts(sub), device, ...set });
      remember({ endpoint: sub.endpoint, device, categories: set.categories, quietFrom: set.quietFrom, quietUntil: set.quietUntil });
      setMsg({ text: "Saved.", ok: true });
      refresh();
    } catch (e) { setMsg({ text: said(e, `Couldn't save: ${(e as Error).message}`), ok: false }); }
    finally { setBusy(false); }
  }
  async function test() {
    if (!mine) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api.notifyTest(mine);
      setMsg(r?.ok ? { text: "Test sent. It should arrive within a minute; if it doesn't, see the steps in the help below.", ok: true }
        : { text: "No device to send to: turn notifications on first.", ok: false });
      window.setTimeout(refresh, 20_000);
    } catch (e) { setMsg({ text: said(e, `Couldn't send a test: ${(e as Error).message}`), ok: false }); }
    finally { setBusy(false); }
  }
  async function turnOff() {
    if (!mine) return;
    setBusy(true); setMsg(null);
    try {
      await api.notifyUnsubscribe(mine);
      await (await (await registration())?.pushManager.getSubscription())?.unsubscribe();
      forget();
      setMine(null);
      setMsg({ text: "Notifications are off for this device.", ok: true });
      refresh();
    } catch (e) { setMsg({ text: said(e, `Couldn't turn them off: ${(e as Error).message}`), ok: false }); }
    finally { setBusy(false); }
  }
  // X7-3 (#1673): any device can be removed here, not only this one: a device the owner does not know of (a borrowed
  // phone, a stolen session) must not keep getting every plan, order and safety notification.
  async function remove(endpoint: string) {
    if (endpoint === mine) { await turnOff(); return; }
    setBusy(true); setMsg(null);
    try {
      await api.notifyUnsubscribe(endpoint);
      setMsg({ text: "That device no longer gets notifications.", ok: true });
      refresh();
    } catch (e) { setMsg({ text: said(e, `Couldn't remove it: ${(e as Error).message}`), ok: false }); }
    finally { setBusy(false); }
  }
  const flip = (k: string) => setCats((ks) => (ks.includes(k) ? ks.filter((x) => x !== k) : [...ks, k]));
  const on = !!(mine && row);
  // W6-23 (#1585): notifications were turned on here and have stopped (the phone dropped the subscription, or the
  // sender marked it gone): say so plainly instead of the plain button
  const lost = !on && !busy && !!remembered() && (!mine || status.data.devices.some((d) => d.endpoint === mine && !d.active));

  return section(<>
    <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>{PUSH_NOTE}</p>
    {status.data.dry_run && <p className="muted" role="note" style={{ fontSize: "var(--t-sm)" }}>Trial mode: notifications are written down but not sent (a test is still sent).</p>}
    <fieldset style={{ border: 0, padding: 0, margin: "0 0 var(--sp-3)", display: "grid", gap: "var(--sp-2)" }}>
      <legend className="cap">Tell me</legend>
      {CATEGORIES.map((c) => (
        <label key={c.id} style={{ display: "flex", gap: "var(--sp-3)", alignItems: "flex-start", minHeight: 44 }}>
          <input type="checkbox" checked={cats.includes(c.id)} onChange={() => flip(c.id)} disabled={busy} style={{ marginTop: "var(--sp-1)" }} />
          <span>{c.label}<br /><span className="muted" style={{ fontSize: "var(--t-cap)" }}>{c.hint}</span></span>
        </label>))}
    </fieldset>
    {cats.includes("order") && <p className="muted" style={{ fontSize: "var(--t-cap)" }} data-note="many-orders">{MANY_ORDERS}</p>}
    <label style={{ display: "flex", gap: "var(--sp-3)", alignItems: "center", minHeight: 44 }}>
      <input type="checkbox" checked={quiet} onChange={() => setQuiet((q) => !q)} disabled={busy} /> Quiet hours (safety still comes)
    </label>
    {quiet && <div style={{ display: "flex", gap: "var(--sp-3)", flexWrap: "wrap", margin: "var(--sp-1) 0 var(--sp-2)" }}>
      <label>From <input type="time" value={from} onChange={(e) => setFrom(e.target.value)} disabled={busy} /></label>
      <label>until <input type="time" value={until} onChange={(e) => setUntil(e.target.value)} disabled={busy} /></label>
      <span className="muted" style={{ fontSize: "var(--t-cap)", flexBasis: "100%" }}>Your time. What comes in quiet hours waits until they end; a reminder that would be late is dropped.</span>
    </div>}
    {lost && !denied && <p className="banner warn" role="alert" data-note="push-lost"><b>Notifications are off on this device.</b>{" "}
      They were on, but {offReason() ?? `the phone no longer accepts them for ${NAME}`}. Nothing arrives here until you turn them on again.</p>}
    {denied ? <p className="loss" role="alert">{PUSH_DENIED}</p> : on ? (
      <div style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap" }}>
        <button type="button" className="primary" disabled={busy} onClick={() => void save()}>Save</button>
        <button type="button" disabled={busy} onClick={() => void test()}>Send test notification</button>
        <button type="button" disabled={busy} onClick={() => void turnOff()}>Turn off on this device</button>
      </div>
    ) : (
      <button type="button" className="primary" disabled={busy || !cats.length} onClick={() => void turnOn()}>
        {busy ? "Turning on…" : "Turn on for this device"}</button>
    )}
    {msg && <p className={msg.ok ? "gain" : "loss"} role={msg.ok ? "status" : "alert"}>{msg.text}</p>}
    {!!status.data.devices.length && (
      <ul aria-label="Devices with notifications" style={{ listStyle: "none", padding: 0, margin: "var(--sp-3) 0 0", display: "grid", gap: "var(--sp-1)", fontSize: "var(--t-sm)" }}>
        {status.data.devices.map((d) => {
          const svc = pushService(d.endpoint, d.channel);
          return <li key={d.endpoint} style={{ display: "flex", gap: "var(--sp-2)", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
            <span><b>{d.device ?? "A device"}</b>{d.endpoint === mine ? " (this one)" : ""}{d.channel === "expo" ? " · app" : ""}
              <span className="muted">{` · added ${when(d.created_at)}`}{!d.active ? " · off (the phone no longer accepts them)" : d.last_ok ? ` · last delivered ${when(d.last_ok)}` : " · nothing delivered yet"}
                {d.last_error && d.last_error_at && (!d.last_ok || d.last_error_at > d.last_ok) ? ` · last error: ${d.last_error}` : ""}</span>
              {svc.known ? <span className="muted">{` · via ${svc.name}`}</span>
                : <span className="loss" role="note">{` · via ${svc.name}: not a browser's push service. If you did not add this device, remove it.`}</span>}
            </span>
            {d.active && <button type="button" disabled={busy} onClick={() => void remove(d.endpoint)}
              aria-label={`Remove ${d.device ?? "this device"}${d.endpoint === mine ? " (this one)" : ""}, via ${svc.name}`}>Remove</button>}
          </li>;
        })}
      </ul>
    )}
    {on && !!status.data.recent.length && (
      <details style={{ marginTop: "var(--sp-2)" }}>
        <summary className="muted" style={{ fontSize: "var(--t-sm)" }}>Last notifications to this device</summary>
        <ul style={{ listStyle: "none", padding: 0, margin: "var(--sp-2) 0 0", display: "grid", gap: "var(--sp-1)", fontSize: "var(--t-cap)" }}>
          {status.data.recent.slice(0, 10).map((m, i) => <li key={i}>{m.title} <span className="muted">· {when(m.created_at)} · {
            ({ sent: "delivered to the push service", pending: "waiting", sending: "sending", failed: "failed", gone: "device gone", dry_run: "trial only", expired: "dropped (too late)" } as Record<string, string>)[m.status] ?? m.status}</span></li>)}
        </ul>
      </details>
    )}
  </>);
}
