// Who is here, decided as the web's Gate does (apps/web/src/main.tsx), with the same sentences (lib/signinwords.ts):
// the e-mail's one-time code, or its button, which opens this app through the website's /open (decision 29), then the second factor
// if the account has one, then the server's answer to "is this the owner?" (kb_claim_owner). A member gets their own
// page, anyone else "Not your dashboard". Nothing here is logged: no address, no code, no invite.
//
// Without a connection the phone opens on this account's last figures, if it has any (lib/snapshot.ts: written only for
// the confirmed owner, at most 24 hours old, always shown with their time). The server still decides when it answers.
import { isAuthRetryableFetchError, type Session } from "@supabase/auth-js";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { AppState } from "react-native";
import { dropAccountKeys, watchUser } from "@kaibot/shared/accountkeys";
import { NO_ACCOUNT, TOO_MANY, isNoAccount, isSignupRefused, takeAttempt } from "@kaibot/shared/attempts";
import type { agreementMeta } from "@kaibot/shared/agreement";
import { cleanEmailCode } from "@kaibot/shared/emailcode";
import { meOrCode } from "@kaibot/shared/meorcode";
import { aalOf, needsCode, tryCode } from "@kaibot/shared/mfa";
import { APP_LINK, type OpenLink } from "@kaibot/shared/openlink";
import { codeError, noConnection, plainError, serverFailed } from "@kaibot/shared/errorwords";
import { holding } from "@kaibot/shared/writes";
import { type Ended, BAD_LINK, EMAIL_NEEDED, NO_FACTOR, REFUSED, emailCodeError, inviteData, inviteProblem, looksLikeEmail } from "@kaibot/shared/signinwords";
import { type Snapshot, clearSnapshot, keepSnapshot, readSnapshot } from "@kaibot/shared/snapshot";
import { makeApi } from "../../web/src/lib/apiCore";
import { again, noReply } from "./patient";
import { stopRealtime } from "./webapi";
import { codeDone, codeSent } from "./signin/step";
import { WEB_URL } from "./env";
import { getClient, type NativeClient } from "./supabase";

export type AuthState =
  | { kind: "loading" } | { kind: "unconfigured" } | { kind: "signedOut"; /** the server ended the session that was here */ ended: Ended | null }
  | { kind: "needsSecondFactor"; session: Session }
  | { kind: "member"; name: string | null; canInvite: boolean }
  /** `failed`: the question had no answer; otherwise the answer was no */
  | { kind: "notOwner"; failed: boolean; paused: boolean; error: unknown; retry: () => void }
  | { kind: "signedIn"; session: Session };

interface AuthApi {
  state: AuthState; client: NativeClient | null;
  /** signed in a moment ago: the card that let them in stays (`state` is still its own) until the server has said whose dashboard it is */
  entering: boolean;
  /** the owner's figures of the last visit, for the first screen (null: none, or the server said this is not the owner) */
  snapshot: Snapshot | null;
  /** each answers what went wrong, in words, or null */
  sendCode(email: string): Promise<string | null>;
  /** `agreement`: the texts that were on screen, by fingerprint, once terms are published (signin/SignUp.tsx) */
  register(code: string, name: string, email: string, agreement?: ReturnType<typeof agreementMeta>): Promise<string | null>;
  verifyCode(email: string, code: string): Promise<string | null>;
  /** the e-mail's button, handed over by the website (app/open.tsx) */
  verifyLink(link: OpenLink): Promise<string | null>;
  verifySecondFactor(code: string): Promise<string | null>;
  signOut(): Promise<void>;
}
const Ctx = createContext<AuthApi | null>(null);

const NOT_SET_UP = "The app is not set up: see apps/mobile/README.md.";
export const NO_NET = plainError(new Error("Network request failed"), "phone");
/** A request that was waited for in full may have arrived all the same. */
export const NO_REPLY = "No answer came within 15 seconds. If you asked for a code, look at your e-mail first; then try again.";
/** The request with the link did not get through, or the server failed on it. A `token_hash` link may be sent again; a `code`
 *  link may not: the library throws its half of the secret away with the first try (auth-js _exchangeCodeForSession). */
export const LINK_UNANSWERED = "The server had a problem, so it is not known whether this link works. Try again in a moment.";
export const LINK_SPENT = "The connection or the server failed while this link was being checked, and a link like this can't be tried twice. Go to sign-in and ask for a new email.";
const words = (e: unknown) => (noReply(e) ? NO_REPLY : plainError(e, "phone"));
/** The answer to a request that did not get through, or whose reply did not: the same thing may be asked again. */
export const notReached = (said: string | null) => said === NO_NET || said === NO_REPLY || said === LINK_UNANSWERED;
/** What a screen's call says when it throws instead of answering. */
const said = async (f: () => Promise<string | null>): Promise<string | null> => {
  try { return await f(); } catch (x) { return words(x); }
};
/** Where the e-mail's button leads: the website's page that opens this app on a phone. Without its address: Supabase's default. */
const linkTo = () => (WEB_URL ? { emailRedirectTo: `${WEB_URL}${APP_LINK}` } : {});
/** A dead spot: the phone says it is connected and nothing gets through, so nothing tells us when it does again. */
const deadSpot = (q: { state: { status: string; error: unknown } }) => (q.state.status === "error" && noConnection(q.state.error) ? 10_000 : false);
const store = () => (typeof localStorage === "undefined" ? null : localStorage);
/** Run at sign-out before the session goes (the phone's notifications: src/notify). */
const leaving = new Set<() => Promise<unknown>>();
export const beforeSignOut = (f: () => Promise<unknown>) => { leaving.add(f); return () => { leaving.delete(f); }; };
const background = (flush: () => void) => {
  const sub = AppState.addEventListener("change", (s) => { if (s !== "active") flush(); });
  return () => sub.remove();
};

export function AuthProvider({ children, client: given }: { children: ReactNode; client?: NativeClient | null }) {
  const client = given === undefined ? getClient() : given, qc = useQueryClient();
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  // why the sign-in form is here, when the server ended the session (lib/meorcode.ts); a new session ends that
  const [ended, setEnded] = useState<Ended | null>(null);
  const api = useMemo(() => (client ? makeApi(client.rpc) : null), [client]);

  // What one account saw is never shown to the next: on sign-out, and when the account changes, every answer goes.
  // Subscribed before the session below, so the cache is empty before the next screen draws.
  useEffect(() => {
    if (!client) return;
    return watchUser(client.auth, () => { stopRealtime(); void qc.cancelQueries(); qc.clear(); clearSnapshot(); dropAccountKeys(store()); });
  }, [client, qc]);
  useEffect(() => keepSnapshot(qc, undefined, background), [qc]);
  useEffect(() => {
    if (!client) return;
    let live = true;
    void client.stored().then((s) => { if (live && s) setSession((now) => (now === undefined ? s : now)); });
    client.auth.getSession().then(async ({ data, error }) => {
      // no connection: the library could not renew the session and answers "none"; what is on the phone still stands
      const s = data.session ?? (error && isAuthRetryableFetchError(error) ? await client.stored() : null);
      if (live) setSession(s);
    }, () => { if (live) setSession(null); });
    const { data } = client.auth.onAuthStateChange((e, s) => { if (live && (s || e !== "INITIAL_SESSION")) { setSession(s); if (s) setEnded(null); } });
    return () => { live = false; data.subscription.unsubscribe(); };
  }, [client]);

  const code = !!session && needsCode(aalOf(session)), uid = session && !code ? session.user.id : null;
  // R28-APP-2: the account's last app may have been removed elsewhere: the server's copy of the session says so. Once each time it is asked.
  useEffect(() => {
    if (code) client?.auth.mfa.listFactors().then(({ data }) => (data && !data.totp.length ? client.auth.refreshSession() : null)).catch(() => {});
  }, [client, code]);
  const snap = useMemo(() => readSnapshot(uid), [uid]);
  // an answer from before the code is not the answer after it (lib/meorcode.ts)
  const [asked, setAsked] = useState(code);
  if (code && !asked) setAsked(true);
  const owner = useQuery({ queryKey: ["owner", uid ?? undefined, asked], queryFn: () => api!.claimOwner(), enabled: !!uid && !!api, staleTime: Infinity, retry: again, ...(snap && holding),
    placeholderData: snap ? true : undefined,
    refetchInterval: deadSpot });
  const me = useQuery({ queryKey: ["me", uid ?? undefined, asked], queryFn: () => meOrCode(api!.meAtSignIn, () => client!.auth.refreshSession(),
    () => { setEnded(snap ? "two-factor" : "over"); return client!.auth.signOut({ scope: "local" }); }), enabled: !!uid && !!api && owner.data === false, staleTime: Infinity, retry: again, refetchInterval: deadSpot });

  // "not the owner" is only half an answer: who it is then can fail or wait in the same way
  const who = owner.data === false ? me : owner, { refetch, isPending, isError, error } = who, paused = who.fetchStatus === "paused";
  const retry = useCallback(() => { void refetch(); }, [refetch]);
  const answer = useMemo<AuthState>(() => {
    if (!client) return { kind: "unconfigured" };
    if (session === undefined) return { kind: "loading" };
    if (!session) return { kind: "signedOut", ended };
    if (code) return { kind: "needsSecondFactor", session };
    if (owner.data === true) return { kind: "signedIn", session };
    if (owner.data === false && me.data?.member) return { kind: "member", name: me.data.name, canInvite: me.data.can_invite === true };
    if (isError || (paused && isPending)) return { kind: "notOwner", failed: true, paused, error, retry };
    return isPending ? { kind: "loading" } : { kind: "notOwner", failed: false, paused: false, error: null, retry };
  }, [client, session, code, owner.data, isPending, isError, error, paused, me.data, retry, ended]);

  // The way in is one movement, not a card, a loading page and the dashboard (the web's Gate does the same): while that
  // question is open after a sign-in, the page it was asked from stays. At a start there is no such page.
  const [door, setDoor] = useState<AuthState | null>(null), wait = answer.kind === "loading";
  const next = answer.kind === "signedOut" || answer.kind === "needsSecondFactor" ? answer : wait ? door : null;
  if (next !== door) setDoor(next);
  const entering = wait && !!door, state = entering ? door : answer;

  const sendCode = useCallback((email: string) => said(async () => {
    if (!client) return NOT_SET_UP;
    if (!looksLikeEmail(email)) return EMAIL_NEEDED;
    const turn = takeAttempt();
    if (!turn.ok) return TOO_MANY(turn.waitMs, "phone");
    // never creates an account: a new one needs an invite
    const { error } = await client.auth.signInWithOtp({ email: email.trim(), options: { shouldCreateUser: false, ...linkTo() } });
    if (!error) await codeSent(email);
    return !error ? null : isNoAccount(error) ? NO_ACCOUNT : words(error);
  }), [client]);
  const register = useCallback((invite: string, name: string, email: string, agreement?: ReturnType<typeof agreementMeta>) => said(async () => {
    if (!client || !api) return NOT_SET_UP;
    if (!looksLikeEmail(email)) return EMAIL_NEEDED;
    const turn = takeAttempt();
    if (!turn.ok) return TOO_MANY(turn.waitMs, "phone");
    const problem = inviteProblem(await api.inviteCheck(invite, email.trim()));
    if (problem) return problem;
    const { error } = await client.auth.signInWithOtp({ email: email.trim(), options: { shouldCreateUser: true, data: { ...inviteData(name, invite), ...(agreement && { agreement }) }, ...linkTo() } });
    if (!error) await codeSent(email);
    return !error ? null : isSignupRefused(error) ? REFUSED : words(error);
  }), [client, api]);
  const verifyCode = useCallback((email: string, typed: string) => said(async () => {
    if (!client) return NOT_SET_UP;
    const { error } = await client.auth.verifyOtp({ email: email.trim(), token: cleanEmailCode(typed), type: "email" });
    if (!error) await codeDone();
    return !error ? null : noReply(error) ? NO_REPLY : emailCodeError(error, "phone");
  }), [client]);
  const verifyLink = useCallback((l: OpenLink) => said(async () => {
    if (!client) return NOT_SET_UP;
    if (!l.tokenHash && !l.code) return BAD_LINK;
    const { error } = l.tokenHash ? await client.auth.verifyOtp({ token_hash: l.tokenHash, type: "email" }) : await client.auth.exchangeCodeForSession(l.code!);
    if (!error) { await codeDone(); return null; }
    const lost = noConnection(error);
    if (!lost && !serverFailed(error)) return BAD_LINK;
    return !l.tokenHash ? LINK_SPENT : lost ? words(error) : LINK_UNANSWERED;
  }), [client]);
  const verifySecondFactor = useCallback((typed: string) => said(async () => {
    if (!client) return NOT_SET_UP;
    const { data, error: none } = await client.auth.mfa.listFactors();
    if (none) return words(none);
    const ids = (data?.totp ?? []).map((f) => f.id);
    if (!ids.length) { // R28-APP-2: removed since; the renewed session needs no code
      const { data: { session: s }, error } = await client.auth.refreshSession();
      if (!s || needsCode(aalOf(s))) return error && noConnection(error) ? words(error) : NO_FACTOR;
      setSession(s);
      return null;
    }
    const { error } = await tryCode(client.auth.mfa, ids, typed);
    if (error) return noReply(error) ? NO_REPLY : codeError(error, "phone");
    setSession((await client.auth.getSession()).data.session);
    return null;
  }), [client]);
  // this phone only: the web stays signed in. The library forgets the session here first, so it works offline too.
  const signOut = useCallback(async () => {
    await Promise.all([...leaving].map((f) => f().catch(() => null)));
    await client?.auth.signOut({ scope: "local" });
    setSession(null);
  }, [client]);

  const value = useMemo(() => ({ state, entering, client, snapshot: owner.data === false ? null : snap, sendCode, register, verifyCode, verifyLink, verifySecondFactor, signOut }),
    [state, entering, client, owner.data, snap, sendCode, register, verifyCode, verifyLink, verifySecondFactor, signOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
export function useAuth(): AuthApi {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
