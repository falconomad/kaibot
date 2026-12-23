import { Suspense, lazy, useEffect, useState } from "react";
import { supa } from "../lib/api";
import { Logo } from "../components/Logo";
import { FROM_SIGNIN, useGlow } from "../lib/glow";
import { NAME } from "../brand/brand";
import { NO_ACCOUNT, TOO_MANY, isNoAccount, takeAttempt } from "../lib/attempts";
import { LOST_AUTHENTICATOR, cleanCode, codeError, isCode } from "../lib/mfa";
import type { Session } from "../lib/supa";
import { isStandalone } from "../pwa/standalone";
import { LINK_PROBLEM_TEXT, linkProblem, withoutLinkParams } from "../lib/signinlink";
import { useOnline } from "../components/Shell";
import { DB_DOWN, DB_DOWN_WHY, dbUnreachable } from "../lib/ownernotes";

/** #1335 e: what kaibo is, in one line, on the sign-in card (was only "Private dashboard."). */
export const ABOUT = `${NAME} is an experiment: it trades US stocks by one fixed rule, on paper, with simulated money. This dashboard is private.`;
/** #1335 d: said on press, instead of a dimmed button that does not say why. */
export const EMAIL_NEEDED = "Type your e-mail address first: the one your invite was sent to.";
export const looksLikeEmail = (s: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim());

// #481: the installed app signs in with the code from the email; since M-3 (#1230) a browser tab offers it too. On demand.
const CodeEntry = lazy(() => import("../pwa/CodeEntry"));
/** Owner report, 5 Dec: from the home screen the emailed link opens the browser, never this app, so there the code is
 *  the way in and is asked for first. A browser tab keeps the link. */
const APP_NOTE = "The link in the email opens your browser, not this app. Use the code instead.";
/** M-3 (#1230): the link signs in only in the browser that asked for it (PKCE); a mail app may open it elsewhere. */
const TAB_NOTE = "Open the link in this same browser, or type the code from the email here. A link opened in another browser or in your mail app can't sign you in.";

export function SignIn() {
  useGlow("signin");
  const app = isStandalone();
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [err, setErr] = useState("");
  // A sign-in link that came back here without signing in (lib/signinlink.ts): said once, then taken off the address bar.
  const [problem] = useState(() => typeof location === "undefined" ? null : linkProblem(location));
  useEffect(() => {
    if (problem) history.replaceState(history.state, "", withoutLinkParams(location));
  }, [problem]);

  async function send(e: React.FormEvent) {
    e.preventDefault();
    // #1335 d: the button stays enabled; an empty or malformed address is said in words on press
    if (!looksLikeEmail(email)) { setErr(EMAIL_NEEDED); setState("error"); return; }
    const turn = takeAttempt();
    if (!turn.ok) { setErr(TOO_MANY(turn.waitMs)); setState("error"); return; }
    setState("sending");
    // Sign-in never creates an account (stakeholder, 24 Nov 2026): a new account needs an invite (/register). For an
    // email without an account Supabase sends nothing and answers otp_disabled.
    const { error } = await supa.auth.signInWithOtp({ email,
      options: { shouldCreateUser: false, emailRedirectTo: `${window.location.origin}/?${FROM_SIGNIN}` } });
    if (error) { setErr(isNoAccount(error) ? NO_ACCOUNT : error.message); setState("error"); } else setState("sent");
  }

  return (
    <div className="center">
      <form className="card" onSubmit={send} noValidate>
        <div className="brand-row"><Logo animate idle large />
          <span className="pill">PAPER</span></div>
        {state === "sent" ? (
          <>
            {app ? (
              <>
                <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Enter the code from your email</h1>
                <p className="muted" style={{ margin: 0 }}>We sent a sign-in code to {email}. It works once and expires in an hour.</p>
                <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>{APP_NOTE}</p>
              </>
            ) : (
              <>
                <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Check your email</h1>
                <p className="muted" style={{ margin: 0 }}>We sent a sign-in link and code to {email}. They work once and expire in an hour.</p>
                <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>{TAB_NOTE}</p>
              </>
            )}
            <Suspense><CodeEntry email={email} /></Suspense>
            <button type="button" onClick={() => setState("idle")}>Use a different email</button>
          </>
        ) : (
          <>
            <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Sign in</h1>
            {problem && <p className="loss" style={{ margin: 0 }} role="alert" data-state="link-problem">{LINK_PROBLEM_TEXT[problem]}</p>}
            <p style={{ margin: 0 }}>{ABOUT}</p>
            <p className="muted" style={{ margin: 0 }}>{app ? "We'll email you a one-time code to type here; no password."
              : "We'll email you a one-time link and code; no password."}</p>
            <label className="cap" htmlFor="email">Email</label>
            <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            {state === "error" && <p className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
            <button className="primary" disabled={state === "sending"}>{state === "sending" ? "Sending…" : app ? "Email me a code" : "Email me a link"}</button>
            <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>Got an invite? <a href="/register">Register with your code</a>.</p>
          </>
        )}
      </form>
    </div>
  );
}

/** Signed in, but this dashboard belongs to another account (or the check failed): nothing of it is shown.
 *  Audit 4, M-4 (#1231): a check that failed for want of a connection is not about ownership. Offline (the device says
 *  so, or the check never got an answer) it says "You seem to be offline", offers Try again only and tries again by
 *  itself when the connection is back; Sign out is kept off that screen, as signing in again needs the email. */
/** A request that never reached a server (the browser's own words for a failed fetch). */
const noConnection = (e: unknown) => /failed to fetch|load failed|fetch failed|networkerror|network request failed/i
  .test(e instanceof Error ? e.message : typeof (e as { message?: unknown })?.message === "string" ? (e as { message: string }).message : "");

export function NotOwner({ failed, retry, error, paused }: { failed: boolean; retry: () => void; error?: unknown; paused?: boolean }) {
  const online = useOnline();
  // Offline: the device says so, the query is waiting for a connection, or the request never reached a server (a failed
  // fetch: a dead spot often leaves navigator.onLine true). A server that answered 502-504 is the database out of reach.
  const offline = failed && (!online || !!paused || noConnection(error));
  const unreachable = failed && !offline && dbUnreachable(error);
  useEffect(() => {
    if (!failed) return;
    const again = () => retry();
    window.addEventListener("online", again);
    return () => window.removeEventListener("online", again);
  }, [failed, retry]);
  const title = offline ? "You seem to be offline." : unreachable ? `${DB_DOWN}.` : failed ? "Couldn't check who owns this dashboard" : "Not your dashboard";
  const why = offline ? "Nothing in the engine changed. This screen tries again when the connection is back."
    : unreachable ? `${DB_DOWN_WHY} Nothing in the engine changed.`
    : failed ? "The server didn't answer. Try again in a moment." : `This ${NAME} belongs to another account. Nothing here is visible to you. Invited? Sign in with the e-mail the invite was sent to.`; // #1335 f
  return (
    <div className="center"><div className="card" data-state={offline ? "offline" : unreachable ? "db-unreachable" : undefined}>
      <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>{title}</h1>
      <p className="muted">{why}</p>
      {failed && <button onClick={retry}>Try again</button>}
      {!offline && !unreachable && <button onClick={() => supa.auth.signOut()}>Sign out</button>}
    </div></div>
  );
}

/** Two-factor sign-in (#892): the account has a verified authenticator app and this session hasn't used it (aal1, next
 *  aal2; lib/mfa.ts). Nothing of the dashboard is fetched or shown until the code is right. On success Supabase Auth
 *  stores the aal2 session and tells the gate (MFA_CHALLENGE_VERIFIED), which then shows the dashboard. */
export function MfaCode({ session }: { session: Session }) {
  useGlow("signin"); // still the way in
  const fromSession = (session.user.factors ?? []).filter((f) => f.factor_type === "totp" && f.status === "verified");
  const [factorId, setFactorId] = useState<string | undefined>(fromSession[0]?.id);
  const [code, setCode] = useState("");
  const [state, setState] = useState<"idle" | "checking" | "error">("idle");
  const [err, setErr] = useState("");
  // The account's factors as the server has them now (the session's copy is from when its token was issued).
  useEffect(() => {
    let live = true;
    supa.auth.mfa.listFactors().then(({ data }) => { if (live && data?.totp[0]) setFactorId(data.totp[0].id); }, () => {});
    return () => { live = false; };
  }, []);

  async function check(e: React.FormEvent) {
    e.preventDefault();
    if (!factorId || !isCode(code)) return;
    setState("checking");
    const { error } = await supa.auth.mfa.challengeAndVerify({ factorId, code: cleanCode(code) });
    if (error) { setErr(codeError(error)); setState("error"); setCode(""); } else setState("idle");
  }

  return (
    <div className="center">
      <form className="card" onSubmit={check}>
        <div className="brand-row"><Logo large /><span className="pill">PAPER</span></div>
        <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Enter your code</h1>
        <p className="muted" style={{ margin: 0 }}>Two-factor sign-in is on for {session.user.email ?? "this account"}. Open your
          authenticator app and type the 6-digit code for {NAME}.</p>
        <label className="cap" htmlFor="mfa-code">6-digit code</label>
        <input id="mfa-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]*" maxLength={7} required
          value={code} onChange={(e) => setCode(e.target.value)} aria-describedby={state === "error" ? "mfa-err" : undefined} />
        {state === "error" && <p id="mfa-err" className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
        {!factorId && <p className="loss" style={{ margin: 0 }} role="alert">No authenticator app was found for this account. Sign out and in again.</p>}
        <button className="primary" disabled={state === "checking" || !factorId || !isCode(code)}>
          {state === "checking" ? "Checking…" : "Continue"}</button>
        <button type="button" onClick={() => supa.auth.signOut()}>Sign out</button>
        {/* W4-13 (#1227): the written way back in without the app */}
        <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>{LOST_AUTHENTICATOR.replace(" here in Settings", " in Settings")}</p>
      </form>
    </div>
  );
}
