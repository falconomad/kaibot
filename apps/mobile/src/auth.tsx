// Sign-in for the app: the e-mail one-time CODE (Supabase Auth's email OTP), not the e-mail link the web's browser tab
// uses, so the app needs no link domain (decision 29). Then the second factor, when the account has one (the web's
// lib/mfa.ts decides). Invite-only stays the server's: the code is sent only to an account that exists
// (shouldCreateUser: false), and kb_me says whether it is the owner's, a member's or neither.
import type { Session } from "@supabase/auth-js";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { cleanEmailCode, isEmailCode } from "@kaibot/shared/emailcode";
import { aalOf, cleanCode, codeError, isCode, needsCode } from "@kaibot/shared/mfa";
import { getClient, type NativeClient } from "./supabase";

export type AuthState =
  | { kind: "loading" } | { kind: "unconfigured" } | { kind: "signedOut" }
  | { kind: "needsSecondFactor"; session: Session } | { kind: "signedIn"; session: Session };

interface AuthApi {
  state: AuthState; client: NativeClient | null;
  sendCode(email: string): Promise<string | null>;
  verifyCode(email: string, code: string): Promise<string | null>;
  verifySecondFactor(code: string): Promise<string | null>;
  signOut(): Promise<void>;
}
const Ctx = createContext<AuthApi | null>(null);

/** Supabase's words for the common failures, in the app's words. */
export function signInError(e: { message: string; code?: string; status?: number }): string {
  if (e.code === "otp_expired" || /expired|invalid/i.test(e.message)) return "That code didn't work or has expired. Ask for a new one.";
  if (e.code === "otp_disabled" || /signups not allowed|user not found/i.test(e.message))
    return "This e-mail has no account here. kaibo is invite-only: register from the invite first.";
  if (e.status === 429 || /rate limit|too many/i.test(e.message)) return "Too many codes asked for. Wait a minute, then try again.";
  return e.message;
}

export const stateOf = (session: Session | null): AuthState =>
  !session ? { kind: "signedOut" } : needsCode(aalOf(session)) ? { kind: "needsSecondFactor", session } : { kind: "signedIn", session };

export function AuthProvider({ children, client: given }: { children: ReactNode; client?: NativeClient | null }) {
  const client = given === undefined ? getClient() : given;
  const [state, setState] = useState<AuthState>(client ? { kind: "loading" } : { kind: "unconfigured" });
  useEffect(() => {
    if (!client) return;
    let live = true;
    client.auth.getSession().then(({ data }) => { if (live) setState(stateOf(data.session)); }, () => { if (live) setState({ kind: "signedOut" }); });
    const { data } = client.auth.onAuthStateChange((_e, s) => { if (live) setState(stateOf(s)); });
    return () => { live = false; data.subscription.unsubscribe(); };
  }, [client]);

  const sendCode = useCallback(async (email: string) => {
    if (!client) return "The app is not set up: see apps/mobile/README.md.";
    const { error } = await client.auth.signInWithOtp({ email: email.trim(), options: { shouldCreateUser: false } });
    return error ? signInError(error) : null;
  }, [client]);
  const verifyCode = useCallback(async (email: string, code: string) => {
    if (!client) return "The app is not set up.";
    if (!isEmailCode(code)) return "Type the 6 to 10 digits from the e-mail.";
    const { error } = await client.auth.verifyOtp({ email: email.trim(), token: cleanEmailCode(code), type: "email" });
    return error ? signInError(error) : null;
  }, [client]);
  const verifySecondFactor = useCallback(async (code: string) => {
    if (!client) return "The app is not set up.";
    if (!isCode(code)) return "Type the 6-digit code from your authenticator app.";
    const { data } = await client.auth.mfa.listFactors();
    const factor = data?.totp[0];
    if (!factor) return "No authenticator app is set up for this account.";
    const { error } = await client.auth.mfa.challengeAndVerify({ factorId: factor.id, code: cleanCode(code) });
    if (error) return codeError(error);
    const { data: s } = await client.auth.getSession();
    setState(stateOf(s.session));
    return null;
  }, [client]);
  const signOut = useCallback(async () => { await client?.auth.signOut({ scope: "local" }); setState({ kind: "signedOut" }); }, [client]);

  const value = useMemo(() => ({ state, client, sendCode, verifyCode, verifySecondFactor, signOut }),
    [state, client, sendCode, verifyCode, verifySecondFactor, signOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
export function useAuth(): AuthApi {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
