// Settings, "Notifications" (decision 28, #1233). Off until the owner turns it on, on each device, from a tap: the
// browser asks for permission only then. On an iPhone it works only in the home-screen app (iOS 16.4 or later). Until
// the owner's steps are done (a key pair, its public half in Vercel, the database update) the card says what is
// missing instead of offering a switch that cannot work.
import { useEffect, useId, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { NAME } from "../brand/brand";
import { DEFAULT_KINDS, PUSH_KINDS, VAPID_KEY, deviceName, keyBytes, pushSupport, subscriptionParts } from "../lib/push";

export const PUSH_NOT_SET_UP = "Not set up yet. The owner's steps are in decision 28 (docs/decisions): a key pair, its public half in Vercel, and the database update for notifications.";
export const PUSH_HOME_SCREEN = `On an iPhone or iPad, notifications work only in the app on the home screen. Add ${NAME} to your home screen (Settings, On your phone), open it from there, and turn them on in its Settings.`;
export const PUSH_UNSUPPORTED = "This browser can't receive notifications.";
export const PUSH_DENIED = "Notifications are blocked for this site. Allow them in the phone's or the browser's settings for this site, then come back here.";
export const PUSH_NOTE = "A notification only points into the app; nothing is decided from it, and no safety rule depends on one arriving. Amounts and tickers are never shown on the lock screen.";

type Reg = { pushManager: { getSubscription(): Promise<PushSubscription | null>; subscribe(o: PushSubscriptionOptionsInit): Promise<PushSubscription> } };
const registration = async (): Promise<Reg | null> => (navigator.serviceWorker ? (await navigator.serviceWorker.ready) as unknown as Reg : null);

export function PushCard({ keyB64 = VAPID_KEY }: { keyB64?: string }) {
  const qc = useQueryClient();
  const support = pushSupport();
  const list = useQuery({ queryKey: ["push-devices"], queryFn: api.pushList, enabled: support === "ok" && !!keyB64, retry: false });
  const [mine, setMine] = useState<string | null | undefined>(undefined);  // this device's endpoint, null: not subscribed
  const [kinds, setKinds] = useState<string[]>(DEFAULT_KINDS);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; ok: boolean } | null>(null);
  const id = useId();

  useEffect(() => {
    if (support !== "ok" || !keyB64) return;
    let live = true;
    void registration().then((r) => r?.pushManager.getSubscription()).then((s) => { if (live) setMine(s?.endpoint ?? null); }, () => { if (live) setMine(null); });
    return () => { live = false; };
  }, [support, keyB64]);
  const row = list.data?.find((d) => d.endpoint === mine);
  useEffect(() => { if (row) setKinds(row.kinds); }, [row?.endpoint]);

  const section = (body: React.ReactNode) => (
    <section className="card" aria-labelledby={`${id}-h`} data-state="push">
      <h2 id={`${id}-h`} style={{ marginBottom: 4 }}>Notifications</h2>
      {body}
    </section>
  );
  if (support === "add-to-home-screen") return section(<p className="muted" style={{ marginBottom: 0 }}>{PUSH_HOME_SCREEN}</p>);
  // the owner's steps come first: until they are done no device can get a notification, whatever it supports
  if (!keyB64 || list.data === null) return section(<p className="muted" style={{ marginBottom: 0 }} data-note="push-not-set-up">{PUSH_NOT_SET_UP}</p>);
  if (support === "unsupported") return section(<p className="muted" style={{ marginBottom: 0 }}>{PUSH_UNSUPPORTED}</p>);
  const denied = typeof Notification !== "undefined" && Notification.permission === "denied";

  async function turnOn() {
    setBusy(true); setMsg(null);
    try {
      if (await Notification.requestPermission() !== "granted") { setMsg({ text: PUSH_DENIED, ok: false }); return; }
      const r = await registration();
      if (!r) throw new Error(PUSH_UNSUPPORTED);
      const sub = (await r.pushManager.getSubscription()) ?? await r.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(keyB64) as BufferSource });
      const saved = await api.pushSubscribe({ ...subscriptionParts(sub), kinds, device: deviceName(navigator.userAgent, navigator.maxTouchPoints) });
      if (saved === null) { setMsg({ text: PUSH_NOT_SET_UP, ok: false }); return; }
      setMine(sub.endpoint);
      setMsg({ text: "Notifications are on for this device.", ok: true });
      void qc.invalidateQueries({ queryKey: ["push-devices"] });
    } catch (e) { setMsg({ text: `Couldn't turn notifications on: ${(e as Error).message}`, ok: false }); }
    finally { setBusy(false); }
  }
  async function save() {
    if (!mine) return;
    setBusy(true); setMsg(null);
    try {
      const sub = await (await registration())?.pushManager.getSubscription();
      if (!sub) { setMine(null); return; }
      await api.pushSubscribe({ ...subscriptionParts(sub), kinds, device: row?.device ?? deviceName(navigator.userAgent, navigator.maxTouchPoints) });
      setMsg({ text: "Saved.", ok: true });
      void qc.invalidateQueries({ queryKey: ["push-devices"] });
    } catch (e) { setMsg({ text: `Couldn't save: ${(e as Error).message}`, ok: false }); }
    finally { setBusy(false); }
  }
  async function turnOff() {
    if (!mine) return;
    setBusy(true); setMsg(null);
    try {
      await api.pushUnsubscribe(mine);
      await (await (await registration())?.pushManager.getSubscription())?.unsubscribe();
      setMine(null);
      setMsg({ text: "Notifications are off for this device.", ok: true });
      void qc.invalidateQueries({ queryKey: ["push-devices"] });
    } catch (e) { setMsg({ text: `Couldn't turn them off: ${(e as Error).message}`, ok: false }); }
    finally { setBusy(false); }
  }
  const flip = (k: string) => setKinds((ks) => (ks.includes(k) ? ks.filter((x) => x !== k) : [...ks, k]));

  return section(<>
    <p className="muted" style={{ fontSize: 14, marginTop: 0 }}>{PUSH_NOTE}</p>
    <fieldset style={{ border: 0, padding: 0, margin: "0 0 12px", display: "grid", gap: 6 }}>
      <legend className="cap">Tell me when</legend>
      {PUSH_KINDS.map((k) => (
        <label key={k.kind} style={{ display: "flex", gap: 10, alignItems: "center", minHeight: 44 }}>
          <input type="checkbox" checked={kinds.includes(k.kind)} onChange={() => flip(k.kind)} disabled={busy} /> {k.label}
        </label>))}
    </fieldset>
    {denied ? <p className="loss" role="alert">{PUSH_DENIED}</p> : mine ? (
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="primary" disabled={busy} onClick={() => void save()}>Save</button>
        <button type="button" disabled={busy} onClick={() => void turnOff()}>Turn off on this device</button>
      </div>
    ) : (
      <button type="button" className="primary" disabled={busy || mine === undefined || !kinds.length} onClick={() => void turnOn()}>
        {busy ? "Turning on…" : "Turn on for this device"}</button>
    )}
    {msg && <p className={msg.ok ? "gain" : "loss"} role={msg.ok ? "status" : "alert"}>{msg.text}</p>}
    {!!list.data?.length && (
      <ul aria-label="Devices with notifications" style={{ listStyle: "none", padding: 0, margin: "12px 0 0", display: "grid", gap: 4, fontSize: 14 }}>
        {list.data.map((d) => <li key={d.endpoint}><b>{d.device ?? "A device"}</b>{d.endpoint === mine ? " (this one)" : ""}
          <span className="muted">{d.last_ok ? ` · last delivered ${new Date(d.last_ok).toLocaleString()}` : " · nothing delivered yet"}{d.last_error ? ` · last error: ${d.last_error}` : ""}</span></li>)}
      </ul>
    )}
  </>);
}
