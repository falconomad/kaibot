// The service worker's logo bucket (pwa/sw.ts): its name is shared with lib/session.ts, which deletes it on sign-out.
// A file of its own so the app's JavaScript does not pull in the worker's source.
export const LOGO_CACHE = "kb-logos-v1";

/** Delete the logo bucket (sign-out). Never throws: no Cache Storage (an old browser, http) only means nothing to do. */
export function dropLogoBucket(): Promise<boolean> {
  try { return globalThis.caches?.delete(LOGO_CACHE).catch(() => false) ?? Promise.resolve(false); } catch { return Promise.resolve(false); }
}
