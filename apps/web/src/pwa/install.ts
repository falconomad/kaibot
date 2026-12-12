// The installable web app (M13 4.7, #481): the service worker's registration and what the Settings page needs to offer
// "add to home screen". Loaded on demand (main.tsx imports ./start after the first paint), so it adds nothing to the
// first load.

/** Chrome's and Edge's install offer (Android and desktop). Safari has none: there the owner uses the Share menu. */
export interface InstallPrompt extends Event {
  prompt(): Promise<unknown>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

let offer: InstallPrompt | null = null;
const subs = new Set<() => void>();
const tell = () => { for (const f of [...subs]) f(); };

/** The browser's install offer, once it has made one (useSyncExternalStore: `subscribe`, `installOffer`). */
export const installOffer = () => offer;
export const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f); }; };
/** Tests only. */
export const resetInstall = () => { offer = null; subs.clear(); };

type Win = Pick<Window, "addEventListener"> & { navigator: { serviceWorker?: { register(url: string): Promise<unknown> } } };

/** Keep the browser's install offer for the Settings page, and register the service worker (the app shell only,
 *  pwa/sw.ts). A browser without service workers, or a failed registration, changes nothing: the site works as before. */
export function startPwa(w: Win = window, swUrl = "/sw.js"): void {
  w.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); offer = e as InstallPrompt; tell(); });
  w.addEventListener("appinstalled", () => { offer = null; tell(); });
  const reg = w.navigator.serviceWorker?.register(swUrl).catch(() => null);
  void keepStorage(w as never);
  if (reg) watchUpdates(w as never, reg);
}

type UpdWin = { addEventListener: Window["addEventListener"]; location: { reload(): void };
  document: { visibilityState: string; addEventListener: Document["addEventListener"] };
  navigator: { serviceWorker?: { controller: unknown; addEventListener: (t: string, f: () => void) => void } } };
/** M-15 (audit 4, #1268): iOS keeps an installed app suspended for days. A deploy in the meantime gives the site a
 *  new worker, which takes over (skipWaiting, clients.claim) and deletes the old store, so the old page's next lazy
 *  chunk fails and it talks to new RPC shapes with old code. So: each time the app comes back to the screen it asks
 *  for a new worker (a resumed app does not navigate, so the browser would not look), and once a new worker has
 *  taken over a page that already had one, the next return to the screen reloads the page on the new build. Never
 *  while it is on screen, so nothing reloads under a finger. A first install (no worker before) reloads nothing. */
export function watchUpdates(w: UpdWin, reg: Promise<{ update?: () => Promise<unknown> } | null | unknown>): void {
  const sw = w.navigator?.serviceWorker;
  if (typeof sw?.addEventListener !== "function" || typeof w.document?.addEventListener !== "function") return;
  let stale = false;
  const had = !!sw.controller;
  sw.addEventListener("controllerchange", () => { if (had) stale = true; });
  w.document.addEventListener("visibilitychange", () => {
    if (w.document.visibilityState !== "visible") return;
    if (stale) { w.location.reload(); return; }
    void reg.then((r) => (r as { update?: () => Promise<unknown> } | null)?.update?.()).catch(() => {});
  });
}

type StorageNav = { storage?: { persisted?: () => Promise<boolean>; persist?: () => Promise<boolean> }; standalone?: boolean };
/** M-8 (audit 4, #1268): the session lives in localStorage, and WebKit evicts an origin's storage when it has not been
 *  used for a while unless the origin is persistent (opened from the home screen counts towards it). From the installed
 *  app, ask once per load for persistent storage; nothing is shown, and a refusal changes nothing (signing in again
 *  with the email code is the way back, M-3). Resolves to whether storage is persistent, or null when not asked. */
export async function keepStorage(w: { navigator: StorageNav; matchMedia?: Display["matchMedia"] } = window as never): Promise<boolean | null> {
  const st = w.navigator.storage;
  if (!st?.persist || !isStandalone(w as Display)) return null;
  try {
    if (await st.persisted?.()) return true;
    return await st.persist();
  } catch { return null; }
}

type Display = { matchMedia?: (q: string) => { matches: boolean }; navigator: { standalone?: boolean } };
/** Opened from the home screen, in its own window (iOS reports it on `navigator.standalone`). No window (a server
 *  render) is a browser tab. */
export const isStandalone = (w: Display | undefined = typeof window === "undefined" ? undefined : window as unknown as Display): boolean =>
  !!w && (w.navigator?.standalone === true || !!w.matchMedia?.("(display-mode: standalone)").matches);

export type Platform = "ios" | "android" | "other";
/** iPadOS says it is a Mac; a Mac with a touch screen is an iPad. */
export function platform(ua: string, touchPoints = 0): Platform {
  if (/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && touchPoints > 1)) return "ios";
  return /Android/.test(ua) ? "android" : "other";
}

/** How to put the app on the home screen, in words, for the browser the owner is in. */
export function installSteps(p: Platform): string[] {
  if (p === "ios") return ["Open this page in Safari.", "Tap the Share button (the square with an arrow).", "Choose \"Add to Home Screen\", then \"Add\"."];
  if (p === "android") return ["Open the browser's menu (the three dots).", "Choose \"Install app\" or \"Add to Home screen\".", "Confirm with \"Install\"."];
  return ["On a phone: open this page in Safari (iPhone) or Chrome (Android).", "Use the browser's Share or menu button.", "Choose \"Add to Home Screen\" or \"Install app\"."];
}
