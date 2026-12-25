// notify-send: the one sender of kaibo's push notifications (migration 0074, docs/ops/notifications.md).
//
// It takes no input. Each call (pg_cron's poke through pg_net when something is due; only a call carrying
// NOTIFY_SEND_SECRET, A6-12) only drains the queue the database has already written: it claims the due deliveries with the service key (kb_notify_claim),
// sends each one, and reports back (kb_notify_report). So a stray call can only send what was due anyway.
//   - webpush: standard Web Push with VAPID (./webpush.ts, WebCrypto only) to the installed web app (iPhone with
//     iOS 16.4 or later from the Home Screen, Android, desktop browsers);
//   - expo: Expo's free push service (https://exp.host/--/api/v2/push/send) to the native app's Expo push token.
// The VAPID key pair is two Edge Function secrets: VAPID_PUBLIC_KEY (the uncompressed P-256 point, URL-safe base64;
// the same value as VITE_VAPID_PUBLIC_KEY in Vercel) and VAPID_PRIVATE_KEY (the private scalar d, URL-safe base64, or
// the private JWK). VAPID_SUBJECT is optional (default: the app's address). No key is ever logged or returned; only the
// public half is written to the database (kb_notify_sender_key) so the app can tell when the two keys differ.

import { planWords } from "./planwords.ts";
import { isPushEndpoint, privateJwkFrom, pushRequest, type Vapid } from "./webpush.ts";

const URL_ = Deno.env.get("SUPABASE_URL") ?? "";
const KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
const EXPO = "https://exp.host/--/api/v2/push/send";

async function rpc<T>(fn: string, args: Record<string, unknown> = {}): Promise<T> {
  const r = await fetch(`${URL_}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers: { apikey: KEY, Authorization: `Bearer ${KEY}`, "Content-Type": "application/json" },
    body: JSON.stringify(args),
  });
  if (!r.ok) throw new Error(`${fn}: HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
  // A void function answers 204 with no body (kb_notify_sender_key): r.json() would throw "Unexpected end of JSON input".
  const text = await r.text();
  return (text ? JSON.parse(text) : null) as T;
}

let cached: Vapid | null = null;
async function vapid(): Promise<Vapid> {
  if (cached) return cached;
  const pub = (Deno.env.get("VAPID_PUBLIC_KEY") ?? "").trim();
  const priv = (Deno.env.get("VAPID_PRIVATE_KEY") ?? "").trim();
  if (!pub || !priv) throw new Error("VAPID_PUBLIC_KEY or VAPID_PRIVATE_KEY is not set");
  const subject = (Deno.env.get("VAPID_SUBJECT") ?? "").trim() || "https://kaibot-zeta.vercel.app";
  cached = { publicKey: pub, privateJwk: privateJwkFrom(pub, priv), subject };
  await rpc<null>("kb_notify_sender_key", { p_public: pub });
  return cached;
}

interface Delivery {
  id: number; channel: "webpush" | "expo"; endpoint: string; p256dh: string | null; auth: string | null;
  title: string; body: string; url: string; tag: string | null; category: string; ttl: number;
  urgency: "normal" | "high";
}
interface Result { id: number; ok: boolean; gone?: boolean; status?: number; error?: string }

async function sendWeb(d: Delivery, v: Vapid): Promise<Result> {
  // X7-3 (#1673): never POST to a host that is not a browser's push service; "gone" switches the device off
  if (!isPushEndpoint(d.endpoint)) return { id: d.id, ok: false, gone: true, error: "not a browser's push service" };
  try {
    const { url, init } = await pushRequest({ endpoint: d.endpoint, p256dh: d.p256dh ?? "", auth: d.auth ?? "" },
      { title: d.title, body: d.body, url: d.url, tag: d.tag }, v, { ttl: d.ttl, urgency: d.urgency, topic: d.tag ?? undefined });
    const r = await fetch(url, { ...init, body: init.body as BodyInit, redirect: "error", signal: AbortSignal.timeout(15000) });
    const text = r.ok ? "" : (await r.text()).slice(0, 200);
    return { id: d.id, ok: r.ok, gone: r.status === 404 || r.status === 410, status: r.status,
             error: r.ok ? undefined : `HTTP ${r.status} ${text}` };
  } catch (e) {
    return { id: d.id, ok: false, error: String((e as Error).message ?? e).slice(0, 200) };
  }
}

async function sendExpo(ds: Delivery[]): Promise<Result[]> {
  const out: Result[] = [];
  for (let i = 0; i < ds.length; i += 100) {  // Expo takes at most 100 messages a request
    const part = ds.slice(i, i + 100);
    try {
      const r = await fetch(EXPO, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(part.map((d) => ({
          to: d.endpoint, title: d.title, body: d.body, data: { url: d.url }, sound: "default",
          priority: d.urgency === "high" ? "high" : "default", ttl: d.ttl, channelId: "default",
        }))),
        signal: AbortSignal.timeout(20000),
      });
      const j = (await r.json().catch(() => ({}))) as { data?: { status: string; message?: string; details?: { error?: string } }[] };
      part.forEach((d, k) => {
        const t = j.data?.[k];
        if (r.ok && t?.status === "ok") out.push({ id: d.id, ok: true, status: r.status });
        else out.push({ id: d.id, ok: false, status: r.status, gone: t?.details?.error === "DeviceNotRegistered",
                        error: (t?.message ?? `HTTP ${r.status}`).slice(0, 200) });
      });
    } catch (e) {
      part.forEach((d) => out.push({ id: d.id, ok: false, error: String((e as Error).message ?? e).slice(0, 200) }));
    }
  }
  return out;
}

async function drain(): Promise<{ sent: number; failed: number }> {
  let sent = 0, failed = 0;
  let v: Vapid | null = null;
  for (let round = 0; round < 5; round++) {  // at most 500 a call; the next poke takes the rest
    const ds = (await rpc<Delivery[]>("kb_notify_claim", { p_limit: 100 })).map(planWords);
    if (!ds.length) break;
    const web = ds.filter((d) => d.channel === "webpush");
    if (web.length && !v) v = await vapid();
    const results: Result[] = [];
    for (let i = 0; i < web.length; i += 10) results.push(...(await Promise.all(web.slice(i, i + 10).map((d) => sendWeb(d, v!)))));
    results.push(...(await sendExpo(ds.filter((d) => d.channel === "expo"))));
    await rpc<number>("kb_notify_report", { p_results: results });
    sent += results.filter((r) => r.ok).length;
    failed += results.filter((r) => !r.ok).length;
  }
  return { sent, failed };
}

// A6-12 (#1587): only the database's poke may run the sender. kaibot.notify_poke (migration 0095) sends the Vault
// secret `kaibot_notify_send_secret` as the header below; once the same value is this function's secret
// NOTIFY_SEND_SECRET, a call without it is refused before anything is read or written. Not set: every call is refused, so
// set both secrets before this version is deployed, or no push goes out (docs/ops/notifications.md).
const SECRET_HEADER = "x-kaibot-notify-secret";

export function sameSecret(a: string, b: string): boolean {
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] ?? 0) ^ (y[i] ?? 0);
  return diff === 0;
}

export function callerAllowed(req: Request, secret: string): boolean {
  if (!secret) return false;
  return sameSecret(req.headers.get(SECRET_HEADER) ?? "", secret);
}

Deno.serve(async (req: Request) => {
  const secret = (Deno.env.get("NOTIFY_SEND_SECRET") ?? "").trim();
  if (!secret) console.error("notify-send: NOTIFY_SEND_SECRET is not set: every call is refused, no push goes out");
  if (!callerAllowed(req, secret)) {
    return new Response(JSON.stringify({ error: "not authorised" }), { status: 401, headers: { "Content-Type": "application/json" } });
  }
  if (!URL_ || !KEY) return new Response(JSON.stringify({ error: "not configured" }), { status: 500 });
  try {
    await vapid();  // fails early (and visibly in the logs) when a secret is missing
    const r = await drain();
    return new Response(JSON.stringify(r), { headers: { "Content-Type": "application/json" } });
  } catch (e) {
    console.error("notify-send:", String((e as Error).message ?? e).slice(0, 300));
    return new Response(JSON.stringify({ error: "failed" }), { status: 500, headers: { "Content-Type": "application/json" } });
  }
});
