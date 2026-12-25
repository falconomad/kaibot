// Two-factor sign-in (TOTP; owner steps Dec, step 18; #892). Supabase Auth has MFA on; these are the parts the gate and
// the Settings card share. Pure, so the gate can decide in the render that has the session, with no flash of the
// dashboard between "signed in" and "asked for the code".
//
// Nothing here makes the code compulsory: an account with no verified factor signs in as before (aal1 -> aal1), so the
// owner can't be locked out by turning this on. Once the account has a verified factor, the database refuses an aal1
// token on every owner and helper path (migration 0061, `kaibot.mfa_ok()`; W6-12, #1598): this gate asks for the code
// so the owner sees the prompt instead of "not authorised".
import type { AuthError } from "@supabase/auth-js";
import type { Session } from "./supa";

type Level = "aal1" | "aal2" | null;
export type Aal = { currentLevel: Level | string; nextLevel: Level | string };

/** The `aal` claim of an access token (Supabase puts it in every token), or null if the token can't be read. */
export function tokenAal(token: string | undefined | null): string | null {
  const part = token?.split(".")[1];
  if (!part) return null;
  try {
    const b64 = part.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(part.length / 4) * 4, "=");
    const aal = (JSON.parse(atob(b64)) as { aal?: unknown }).aal;
    return typeof aal === "string" ? aal : null;
  } catch { return null; }
}

/** The same answer as auth-js's `mfa.getAuthenticatorAssuranceLevel()` for the stored session (pinned by mfa.test.ts
 *  against the real AuthClient): the token's level now, and aal2 next if the user has a verified factor. */
export function aalOf(session: Pick<Session, "access_token" | "user"> | null): Aal {
  if (!session) return { currentLevel: null, nextLevel: null };
  const currentLevel = tokenAal(session.access_token);
  const verified = (session.user?.factors ?? []).some((f) => f.status === "verified");
  return { currentLevel, nextLevel: verified ? "aal2" : currentLevel };
}

/** Ask for the code: the account has a verified factor and this session has not used it yet. A session without a
 *  factor never needs one. */
export const needsCode = (a: Aal): boolean => a.nextLevel === "aal2" && a.currentLevel !== "aal2";

/** R4-APP-1: who is here, after the server said "not the owner". It says so of the owner too when two-factor was turned on
 *  with another device: this session is from before and does not know of the factor. So for anyone who is no member the
 *  session is renewed, once, before "Not your dashboard" may be said: with a verified factor in it the gate asks for the
 *  code, and this never answers (what the server says after the code is asked anew). A renewal that did not get through is
 *  an error, never a "no". */
export async function meOrCode<T extends { member?: boolean } | null>(me: () => Promise<T>,
  renew: () => Promise<{ data: { session: Session | null }; error: AuthError | null }>): Promise<T> {
  const m = await me();
  if (m?.member) return m;
  const { data, error } = await renew();
  if (error) throw error;
  return needsCode(aalOf(data.session)) ? new Promise<T>(() => undefined) : m;
}

/** A code as an authenticator app shows it: six digits. Spaces (some apps show "123 456") are dropped. */
export const cleanCode = (s: string): string => s.replace(/\s+/g, "");
export const isCode = (s: string): boolean => /^\d{6}$/.test(cleanCode(s));

/** Audit 4, W4-13 (#1227): the way back in without the authenticator app (docs/ops/mfa.md, "Lost the phone?"). */
export const LOST_AUTHENTICATOR = "Lost the phone with your authenticator app? In the Supabase dashboard open Authentication, "
  + "Users, this account, and delete its MFA factor. The next sign-in asks for the email only; then add a new app here in Settings.";
