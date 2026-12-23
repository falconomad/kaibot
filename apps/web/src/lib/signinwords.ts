// Every sentence of the way in (sign-in, the code, the second factor, the invite page, "not your dashboard", a member's
// page), in one pure place: the web's pages and the phone app (apps/mobile/src/signin) both show these.
import { NAME } from "../brand/brand";
import type { InviteCheck, InviteReason } from "./api";
import { DB_DOWN, DB_DOWN_WHY, dbUnreachable } from "./ownernotes";

/** #1335 e: what kaibo is, in one line, on the sign-in card (was only "Private dashboard."). */
export const ABOUT = `${NAME} is an experiment: it trades US stocks by one fixed rule, on paper, with simulated money. This dashboard is private.`;
/** #1335 d: said on press, instead of a dimmed button that does not say why. */
export const EMAIL_NEEDED = "Type your e-mail address first: the one your invite was sent to.";
export const looksLikeEmail = (s: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim());
/** Owner report, 5 Dec: from the home screen the emailed link opens the browser, never this app, so there the code is
 *  the way in and is asked for first. A browser tab keeps the link. */
export const APP_NOTE = "The link in the email opens your browser, not this app. Use the code instead.";
export const APP_LEAD = "We'll email you a one-time code to type here; no password.";
export const APP_SENT = (email: string) => `We sent a sign-in code to ${email}. It works once and expires in an hour.`;
export const BAD_EMAIL_CODE = "That code didn't work. Check the digits, or ask for a new email: a code works once and expires in an hour.";

/** The request with the link did not get through, or the server failed on it. A `token_hash` link may be sent again; a `code`
 *  link may not: the library throws its half of the secret away with the first try (auth-js _exchangeCodeForSession). */
export const LINK_UNANSWERED = "The server had a problem, so it is not known whether this link works. Try again in a moment.";
export const LINK_SPENT = "The connection or the server failed while this link was being checked, and a link like this can't be tried twice. Go to sign-in and ask for a new email.";

export const REASON: Record<InviteReason, string> = {
  unknown: "That code isn't an invite. Check it, or ask for a new invite.",
  revoked: "That invite was withdrawn by the person who sent it. Ask them for a new one.",
  used: "That invite has been used. Sign in with your email instead.",
  expired: "That invite has expired (invites last 7 days). Ask for a new one.",
  email_mismatch: "This invite is for a different email. Use the address the invite was sent to.",
};
/** 0048 (#721): the check answers only whether the code is open, so the page says the same for every refusal: a
 *  stranger holding a code learns nothing more (which address it is for, or whether it was used or withdrawn). */
export const NOT_USABLE = "That code can't be used. It may be mistyped, used, withdrawn or expired (invites last 7 days). Check it, or ask for a new invite.";
export const NOT_OPEN = "Registration isn't open yet: the database update for invites (migration 0045) hasn't been applied. Ask the owner.";
// 0048: the check no longer compares the email, so a wrong address is refused here, by the database: say so first
export const REFUSED = "This invite can't create an account with this email. Use the address the invite was sent to; if you did, the invite may have expired or the account limit is reached. Ask for a new invite.";
/** What the check of an invite says, or null when the code is open. Before 0048 the answer carries a reason; from 0048 on
 *  it does not, and one message stands for all. No answer at all: the migration is not applied. */
export function inviteProblem(check: InviteCheck | null): string | null {
  if (check === null) return NOT_OPEN;
  if (check.ok) return null;
  return check.reason && Object.hasOwn(REASON, check.reason) ? REASON[check.reason] : NOT_USABLE;
}
export const REGISTER_LEAD = "Use the email the invite was for. We'll email you a link to finish; no password.";
/** What goes with the account's first email: the database's trigger (0045) reads both. */
export const inviteData = (name: string, code: string) => ({ name: name.trim().slice(0, 60), invite_code: code.trim() });

export const MFA_LEAD = (email: string | undefined) =>
  `Two-factor sign-in is on for ${email ?? "this account"}. Open your authenticator app and type the 6-digit code for ${NAME}.`;
export const NO_FACTOR = "No authenticator app was found for this account. Sign out and in again.";

/** A request that never reached a server (the browser's own words for a failed fetch). */
export const noConnection = (e: unknown) => /failed to fetch|load failed|fetch failed|networkerror|network request failed/i
  .test(e instanceof Error ? e.message : typeof (e as { message?: unknown })?.message === "string" ? (e as { message: string }).message : "");
/** The page of someone signed in whose dashboard this is not, or not known to be. Offline: the device says so, the check
 *  is waiting for a connection, or it never reached a server (a dead spot often leaves the device "online"). A server
 *  that answered 502-504 is the database out of reach. */
export function gateWords({ failed, online, paused, error }: { failed: boolean; online: boolean; paused?: boolean; error?: unknown }) {
  const offline = failed && (!online || !!paused || noConnection(error));
  const unreachable = failed && !offline && dbUnreachable(error);
  const title = offline ? "You seem to be offline." : unreachable ? `${DB_DOWN}.` : failed ? "Couldn't check who owns this dashboard" : "Not your dashboard";
  const why = offline ? "Nothing in the engine changed. This screen tries again when the connection is back."
    : unreachable ? `${DB_DOWN_WHY} Nothing in the engine changed.`
    : failed ? "The server didn't answer. Try again in a moment." : `This ${NAME} belongs to another account. Nothing here is visible to you. Invited? Sign in with the e-mail the invite was sent to.`; // #1335 f
  return { offline, unreachable, title, why };
}

export const WELCOME = (name: string | null) => (name ? `Welcome, ${name}` : "Welcome");
export const MEMBER_WHY = `You're registered. ${NAME}'s dashboard is the owner's private paper run, and it isn't shared with other accounts yet. When it is, it'll appear here; you don't need to do anything.`;
