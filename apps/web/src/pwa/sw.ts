// The service worker of the installable web app (M13 4.7, #481), written by the build (vite.config.ts `pwa`) as
// /sw.js. It keeps the APP SHELL only: the page, the app's own JavaScript and CSS, and the four preloaded font files. Nothing
// else is ever stored, and that is the point: a trading dashboard must never show a stored price, pot or position as
// if it were now. So:
// - only GET requests to this site are looked at; Supabase (the data API, sign-in, the price stream) and the logo CDN
//   are other hosts and pass straight through;
// - /api/* (live marks, stock summaries, the ticker check, the logo lookup) passes straight through;
// - a page navigation goes to the network first; the stored page answers only when the network does not (offline),
//   and then every data request fails and the pages say "You seem to be offline";
// - the app's hashed files under /assets/ and the shell list are answered from the store, and stored on first use
//   only when they really are JavaScript or CSS (the host answers a missing file with the page, which must not be
//   stored under a script's name).
// A new build has a new list, so a new store name; the old store is deleted when the new worker takes over.
// Used by vite.config.ts and the tests only: none of this ships in the app's JavaScript.
// Logos (owner, 14 Dec 2026; P7-9 #1640): the one exception to "/api/* passes straight through" is this site's own logo
// address /api/logo (api/logo.ts, GETs with one source parameter), kept in its own bucket LOGO_CACHE so a restarted app
// draws its logos without asking again. (Before P7-9 the bucket held cdn.tickerlogos.com's files; the browser no longer
// asks any logo host itself.) Cache-first; each entry is kept LOGO_DAYS days, a 404 (and an opaque answer, whose status cannot be read)
// one day; at most LOGO_MAX entries, the oldest stored dropped past that. Only a 200 is stored, plus a 404 and an
// opaque answer to a no-cors request; anything else (an error, a redirect) passes on and is never stored. A logo is
// public and holds no price or account, so it may be shown from the store. The bucket is never a shell store, so a new
// build keeps it; sign-out deletes it (lib/session.ts).
// Push (migration 0074, #1233): the worker also shows the notifications the sender (supabase/functions/notify-send)
// pushes, and a tap opens the page the notification names, in the open app if there is one. Nothing is stored.

import { BRAND } from "../brand/brand";
import { LOGO_CACHE } from "./logobucket";

export { LOGO_CACHE };

export const SW_PATH = "sw.js";
export const CACHE_PREFIX = "kb-shell-";
/** P7-9 (#1640): logos are loaded from this site's own /api/logo (api/logo.ts); only those answers live in the logo
 *  bucket LOGO_CACHE (Cache Storage). */
export const LOGO_PATH = "/api/logo";
export const LOGO_DAYS = 30;
export const LOGO_MAX = 600;
/** Marks the small entry that holds when its logo was stored and for how long (a key of the logo bucket only). */
export const LOGO_STAMP = "kb-stored";
/** The fonts index.html preloads (public/fonts). */
export const SHELL_FONTS = [400, 500, 600, 700].map((w) => `/fonts/outfit-core-${w}-normal.woff2`);

/** The shell's files from the build's output names: the page, every script and stylesheet of the app, the fonts. */
export function shellFiles(outputs: string[]): string[] {
  const assets = outputs.filter((f) => /^assets\/[^/]+\.(?:js|css)$/.test(f)).map((f) => `/${f}`).sort();
  return ["/", ...assets, ...SHELL_FONTS];
}

/** A short name for a list of files (their names carry their content's hash): a new build gets a new store. */
export function shellVersion(files: string[]): string {
  let h = 0x811c9dc5;
  for (const c of files.join("\n")) h = Math.imul(h ^ c.charCodeAt(0), 0x01000193) >>> 0;
  return h.toString(16).padStart(8, "0");
}

export function swSource(files: string[]): string {
  return `// The app shell only. Written by the build (apps/web/src/pwa/sw.ts); do not edit.
// Never stored: anything from another host (the data API, sign-in, prices), /api/*, anything that is not a GET.
// The one exception: company logos from the logo CDN, in their own bucket (cache-first, 30 days, at most 600).
const CACHE = ${JSON.stringify(CACHE_PREFIX + shellVersion(files))};
const SHELL = ${JSON.stringify(files)};
const KEEP = new Set(SHELL);
const ASSET = /^\\/assets\\/[^/]+\\.(?:js|css)$/;
const CODE = /javascript|text\\/css/;
const LOGOS = ${JSON.stringify(LOGO_CACHE)};
const DAY = 864e5, LOGO_TTL = ${LOGO_DAYS} * DAY, LOGO_MAX = ${LOGO_MAX};
const LOGO_PATH = ${JSON.stringify(LOGO_PATH)};
const STAMP = ${JSON.stringify("&" + LOGO_STAMP + "=")};
// an opaque answer (a no-cors request): its status cannot be read, and it can never answer a CORS request
const opaque = (r) => r.type === ${JSON.stringify("opaque")};

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // the page is fetched fresh; the other files carry their content's hash in their name (the fonts never change)
    await cache.addAll(SHELL.map((u) => (u === "/" ? new Request(u, { cache: "reload" }) : u)));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const k of await caches.keys()) if (k.startsWith(${JSON.stringify(CACHE_PREFIX)}) && k !== CACHE) await caches.delete(k);
    await self.clients.claim();
  })());
});

// The logo bucket. Each logo URL (no query string) has a stamp entry "<url>?kb-stored=" whose body is
// "<stored at ms> <kept for ms>". Cache Storage keeps entries in the order they were put, so the first logos in keys()
// are the oldest stored.
const stampKey = (u) => u + STAMP;
async function logo(req) {
  const key = req.url, cache = await caches.open(LOGOS);
  const hit = await cache.match(key);
  let fresh = false;
  if (hit) {
    const s = await cache.match(stampKey(key));
    const [at, ttl] = s ? (await s.text()).split(" ").map(Number) : [0, 0];
    fresh = Date.now() - at < ttl && (!opaque(hit) || req.mode === "no-cors");
    if (fresh) return hit;
  }
  let res;
  try { res = await fetch(req); } catch (e) {
    if (hit && (!opaque(hit) || req.mode === "no-cors")) return hit;   // offline: an old logo beats none
    throw e;
  }
  const ttl = res.status === 200 ? LOGO_TTL : res.status === 404 || (opaque(res) && req.mode === "no-cors") ? DAY : 0;
  if (ttl) {
    try {
      await cache.put(key, res.clone());
      await cache.put(stampKey(key), new Response(Date.now() + " " + ttl));
      await trimLogos(cache);
    } catch (e) { /* a full quota only costs the cache */ }
  } else if (hit) {
    await cache.delete(key); await cache.delete(stampKey(key));
  }
  return res;
}
async function trimLogos(cache) {
  const keys = (await cache.keys()).filter((r) => !r.url.endsWith(STAMP));
  for (const r of keys.slice(0, Math.max(0, keys.length - LOGO_MAX))) { await cache.delete(r); await cache.delete(stampKey(r.url)); }
}

const NAV_WAIT_MS = 4000;

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  // P7-9 (#1640): this site's own logo address; one source parameter (t, f or m), never a stamp key
  if (url.origin === self.location.origin && url.pathname === LOGO_PATH && url.search && !url.searchParams.has(${JSON.stringify(LOGO_STAMP)})) {
    event.respondWith(logo(req));
    return;
  }
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  if (req.mode === "navigate") {
    // W6-12 (#1598): on a very slow link the stored page is used after NAV_WAIT_MS instead of a blank screen; the
    // network's answer is still used whenever it comes first, and when nothing is stored the page waits for it
    event.respondWith((async () => {
      const stored = async () => (await (await caches.open(CACHE)).match("/")) || null;
      const net = fetch(req);
      try {
        const first = await Promise.race([net, new Promise((r) => setTimeout(() => r(null), NAV_WAIT_MS))]);
        if (first) return first;
        const s = await stored();
        if (s) { net.catch(() => null); return s; }
        return await net;
      } catch (e) { return (await stored()) || Response.error(); }
    })());
    return;
  }
  if (!KEEP.has(url.pathname) && !ASSET.test(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const hit = await cache.match(url.pathname);
    if (hit) return hit;
    const res = await fetch(req);
    if (res.ok && (KEEP.has(url.pathname) || CODE.test(res.headers.get("content-type") || ""))) {
      await cache.put(url.pathname, res.clone());
    }
    return res;
  })());
});

// Push: a message is JSON { title, body, url, tag }. A missing or broken one still shows a plain notification (iOS
// ends the subscription of a site that receives a push and shows nothing). Only a path on this site is opened:
// W6-32 (#1599) the address is resolved against this site and kept only when its origin is this site's ("/\\host"
// is read as "//host" by browsers).
function sitePath(raw) {
  if (typeof raw !== "string" || !raw) return "/";
  try {
    const u = new URL(raw, self.location.origin);
    return u.origin === self.location.origin ? u.pathname + u.search + u.hash : "/";
  } catch (e) { return "/"; }
}

self.addEventListener("push", (event) => {
  let m = {};
  try { m = event.data ? event.data.json() : {}; } catch (e) { m = {}; }
  const title = typeof m.title === "string" && m.title ? m.title.slice(0, 120) : ${JSON.stringify(BRAND)};
  const url = sitePath(m.url);
  event.waitUntil(self.registration.showNotification(title, {
    body: typeof m.body === "string" ? m.body.slice(0, 300) : ${JSON.stringify(`Open ${BRAND} to see what happened.`)},
    tag: typeof m.tag === "string" && m.tag ? m.tag.slice(0, 64) : undefined,
    icon: "/icons/icon-192.png", badge: "/icons/icon-192.png", data: { url },
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const raw = event.notification.data && event.notification.data.url;
  const url = sitePath(raw);
  event.waitUntil((async () => {
    const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of open) {
      if (new URL(c.url).origin !== self.location.origin) continue;
      try {
        const there = "navigate" in c ? (await c.navigate(url)) || c : c;
        if ("focus" in there) await there.focus();
        return;
      } catch (e) { /* an uncontrolled page cannot be navigated: open a window instead */ }
    }
    await self.clients.openWindow(url);
  })());
});

// W6-23 (#1585): the browser replaced or dropped this device's subscription. Subscribe again with the same key when
// the browser gave no new one, and tell the open pages: the app sends the new endpoint to the database
// (lib/pushcheck.ts; a page opened later does the same at its start). The worker itself has no sign-in to do it.
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil((async () => {
    let sub = event.newSubscription || null;
    const key = event.oldSubscription && event.oldSubscription.options && event.oldSubscription.options.applicationServerKey;
    if (!sub && key) {
      try { sub = await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }); } catch (e) { sub = null; }
    }
    const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of open) { try { c.postMessage({ type: "kb-push-changed" }); } catch (e) { /* a closed page */ } }
  })());
});
`;
}
