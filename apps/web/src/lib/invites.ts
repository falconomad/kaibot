// kb_invite_list's answer, made safe to read (pure: no Supabase client, so the page tests import it as it is).
import type { InviteList, InviteRow } from "./api";
import { said } from "./writes";

/** A count the answer may leave out: null unless it is a finite number. */
const count = (v: unknown) => { const n = v === null || v === undefined || v === "" ? NaN : Number(v); return Number.isFinite(n) ? n : null; };

/** kb_invite_list's answer as the invite card reads it: `invites` always a list and the counts numbers (or null when
 * not sent). 0045/0046 always send all three, but a body of another shape must leave the card empty, not throw and
 * blank the whole Settings page (it did with the design audit's mock, which had no kb_invite_list). null stays null:
 * it means the migration is not applied. */
export function fixInviteList(r: unknown): InviteList | null {
  if (r === null || r === undefined) return null;
  const o = (typeof r === "object" ? r : {}) as Partial<Record<keyof InviteList, unknown>>;
  const rows = Array.isArray(o.invites) ? (o.invites as InviteRow[]).filter((i) => i && typeof i === "object") : [];
  return { cap: count(o.cap), taken: count(o.taken), invites: rows };
}

/** Audit 4, W4-13 (#1227): kb_invite_create's refusals (migrations 0045, 0046, 0048, 0061) in plain words, not the
 *  server's sentence. Three reasons stop the owner: the address has an account, every place is taken, or the database
 *  does not accept this session for invites (not the owner, or two-factor sign-in on and this session has not used
 *  the code). Anything else keeps the server's words after a plain lead. */
export const INVITE_HAS_ACCOUNT = "This email already has an account, so it can't get an invite. They can sign in with it.";
export const INVITE_NOT_EMAIL = "That isn't an email address. Check it and try again.";
export const INVITE_SESSION = "The database didn't accept this session for invites. Sign out and sign in again (with your "
  + "authenticator code if two-factor sign-in is on), then try again.";
export const INVITE_FULL = (cap: number | null) => `All ${cap ?? "the"} places are taken (accounts and open invites count). `
  + "Revoke an open invite below to free one.";
export const INVITE_OFFLINE = "Couldn't reach the database. Nothing was created; try again in a moment.";
export const INVITE_EMAIL_HELP = "Their email didn't arrive? It is sent when they register, from the sign-in service, and "
  + "can take a few minutes: ask them to check spam, then register again with the same link or code (it works until it is used).";

export function inviteErrorText(e: unknown): string {
  const x = (e && typeof e === "object" ? e : {}) as { message?: unknown; code?: unknown };
  const msg = typeof x.message === "string" ? x.message : typeof e === "string" ? e : "";
  const code = typeof x.code === "string" ? x.code : "";
  if (/can't be made for this email|can''t be made|has an account already/i.test(msg)) return INVITE_HAS_ACCOUNT;
  const full = /invite limit reached:\s*(\d+)/i.exec(msg);
  if (full || /invite limit reached/i.test(msg)) return INVITE_FULL(full ? Number(full[1]) : null);
  if (/not an email address/i.test(msg)) return INVITE_NOT_EMAIL;
  if (code === "42501" || /not authori[sz]ed|permission denied/i.test(msg)) return INVITE_SESSION;
  if (/failed to fetch|load failed|fetch failed|networkerror|network request failed/i.test(msg)) return INVITE_OFFLINE;
  return msg ? said(e, `Couldn't create the invite: ${msg}`) : "Couldn't create the invite. Try again in a moment.";
}
