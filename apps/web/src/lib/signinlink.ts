// A sign-in link that came back without signing in (audit 4, M-3, #1230). The emailed link uses PKCE: it signs in only
// in the browser that asked for it, because that browser holds the verifier. Opened in another browser or in a mail
// app's own webview, it returns to `/?from=signin&code=<uuid>` and auth-js finds no verifier: it makes no request and
// says nothing, so the page was the plain sign-in form. An expired or used link returns with `error`, `error_code` or
// `error_description` (in the query or the fragment): the same silent form. Both now say what happened, in one line.
//
// Read only on the sign-in page, i.e. after auth-js has finished with the URL and there is no session: a `code` still in
// the address bar is one that did not sign in (a good exchange removes it). /register keeps its own `?code=` (an invite).

export type LinkProblem = "other-browser" | "expired" | null;

export const LINK_PROBLEM_TEXT: Record<Exclude<LinkProblem, null>, string> = {
  "other-browser": "That link was opened in a different browser or app than the one that asked for it, so it could not "
    + "sign you in. Ask for a new email below, then type its code here or open its link in this same browser.",
  expired: "That link has expired or was already used. Ask for a new email below, then type its code here or open its "
    + "link in this same browser.",
};

const AUTH_KEYS = ["code", "error", "error_code", "error_description"];

/** What the URL of this load says about a sign-in link, if anything. */
export function linkProblem(loc: Pick<Location, "search" | "hash" | "pathname">): LinkProblem {
  if (loc.pathname === "/register") return null;
  const q = new URLSearchParams(loc.search);
  const h = new URLSearchParams(loc.hash.replace(/^#/, ""));
  if (["error", "error_code", "error_description"].some((k) => q.has(k) || h.has(k))) return "expired";
  if (q.get("code")) return "other-browser";
  return null;
}

/** The same URL without the link's leftovers, so a reload does not say it again. */
export function withoutLinkParams(loc: Pick<Location, "search" | "hash" | "pathname">): string {
  const q = new URLSearchParams(loc.search);
  for (const k of AUTH_KEYS) q.delete(k);
  const h = new URLSearchParams(loc.hash.replace(/^#/, ""));
  const authHash = AUTH_KEYS.some((k) => h.has(k));
  const qs = q.toString();
  return `${loc.pathname}${qs ? `?${qs}` : ""}${authHash ? "" : loc.hash}`;
}
