// The address behind the button of kaibo's sign-in e-mails: /open (owner, 23 Dec 2026: "from my phone it should first
// redirect to the app; only on the desktop to the web"). On a phone the page there hands the link to the phone app
// (kaibo://open?...), on a computer it goes on to the website. No DOM here: the web's pages/OpenLink.tsx and the phone
// app's app/open.tsx both read a link with this.
//
// Why a page in between and not a link that opens the app by itself (universal links): Apple gives those only to a paid
// developer account, and the owner's iPhone app is signed with a free one (decision 29).
//
// What a link carries, one of:
// - `code`: the e-mail's link went through Supabase's own address first. Only the place that asked for the e-mail can use
//   it (PKCE), so a link asked for in the app says so (`app=1`).
// - `token_hash`: the e-mail template names this page itself (docs/ops/sign_in_email.md). Works anywhere, once.
// - `error`: Supabase refused it (used, or older than an hour).

/** Where a sign-in e-mail asked for in the phone app leads, on the website. */
export const APP_LINK = "/open?app=1";
export const APP_SCHEME = "kaibo";
/** The Android app's name (apps/mobile/app.json): Android opens this app and no other that claims `kaibo:`. */
export const ANDROID_APP = "dev.kaibo.personal";

export interface OpenLink { code: string | null; tokenHash: string | null; failed: boolean; /** asked for in the phone app */ app: boolean }

const token = (v: string | null | undefined) => (v && /^[\w-]{6,200}$/.test(v) ? v : null);

export function readLink(search: string, hash = ""): OpenLink {
  const q = new URLSearchParams(search), h = new URLSearchParams(hash.replace(/^#/, ""));
  const code = token(q.get("code")), tokenHash = token(q.get("token_hash"));
  // `via`: the template's {{ .RedirectTo }}, the address the e-mail was asked with. Read for the mark only, never followed.
  const app = q.get("app") === "1" || /[?&]app=1(&|$)/.test(q.get("via") ?? "");
  return { code, tokenHash, app, failed: !code && !tokenHash && ["error", "error_code", "error_description"].some((k) => q.has(k) || h.has(k)) };
}

const carried = (l: OpenLink) => (l.tokenHash ? `?token_hash=${l.tokenHash}` : l.code ? `?code=${l.code}` : l.failed ? "?error=link" : "");

export type Phone = "iphone" | "android" | null;
/** An iPad calls itself a Mac; it is the one with a touch screen. */
export function phoneOf(n: { userAgent: string; maxTouchPoints?: number }): Phone {
  if (/android/i.test(n.userAgent)) return "android";
  return /iphone|ipad|ipod/i.test(n.userAgent) || (/macintosh/i.test(n.userAgent) && (n.maxTouchPoints ?? 0) > 1) ? "iphone" : null;
}

/** The address that opens the app. Android's form also says where to go when the app is not on the phone. */
export function appAddress(l: OpenLink, phone: Exclude<Phone, null>, origin: string): string {
  if (phone === "iphone") return `${APP_SCHEME}://open${carried(l)}`;
  return `intent://open${carried(l)}#Intent;scheme=${APP_SCHEME};package=${ANDROID_APP};S.browser_fallback_url=${encodeURIComponent(`${origin}${webAddress(l)}`)};end`;
}

/** Tried without a tap: on Android always (without the app it goes on to the website); on an iPhone only when the app asked
 *  for this e-mail, because an iPhone without the app shows an error box. */
export const opensByItself = (l: OpenLink, phone: Phone) => phone === "android" || (phone === "iphone" && l.app);

/** The same link on the website. A `token_hash` stays on /open, which signs in with it (`web=1`: the app is not tried). */
export function webAddress(l: OpenLink): string {
  if (l.tokenHash) return `/open?web=1&token_hash=${l.tokenHash}`;
  return l.code ? `/?from=signin&code=${l.code}` : l.failed ? "/?error=link" : "/";
}
export const staysOnWeb = (search: string) => new URLSearchParams(search).get("web") === "1";
