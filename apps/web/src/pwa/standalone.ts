// Split out of pwa/install.ts so the sign-in page (first load) can ask this without the rest of install.ts (size budget,
// #297); install.ts re-exports it, so every other import stays as it was.
export type Display = { matchMedia?: (q: string) => { matches: boolean }; navigator: { standalone?: boolean } };
/** Opened from the home screen, in its own window (iOS reports it on `navigator.standalone`). No window (a server
 *  render) is a browser tab. */
export const isStandalone = (w: Display | undefined = typeof window === "undefined" ? undefined : window as unknown as Display): boolean =>
  !!w && (w.navigator?.standalone === true || !!w.matchMedia?.("(display-mode: standalone)").matches);
