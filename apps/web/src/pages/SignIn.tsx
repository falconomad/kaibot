import { Suspense, useEffect, useState } from "react";
import { supa } from "../lib/api";
import { Logo } from "../components/Logo";
import { FROM_SIGNIN, useGlow } from "../lib/glow";
import { NO_ACCOUNT, TOO_MANY, isNoAccount, takeAttempt } from "../lib/attempts";
import { LOST_AUTHENTICATOR, aalOf, isCode, isGone, needsCode, tryCode } from "../lib/mfa";
import type { Session } from "../lib/supa";
import { isStandalone } from "../pwa/standalone";
import { LINK_PROBLEM_TEXT, linkProblem, withoutLinkParams } from "../lib/signinlink";
import { lazyPage } from "../components/lazyPage";
import { through, useCardTitle } from "../lib/door";
import { useOnline } from "../components/Shell";
import { ABOUT, APP_LEAD, APP_NOTE, APP_SENT, EMAIL_NEEDED, ENDED, type Ended, MFA_LEAD, NO_FACTOR, gateWords, looksLikeEmail } from "../lib/signinwords";
import { codeError, plainError } from "../lib/errorwords";

// #481: the installed app signs in with the code from the email; since M-3 (#1230) a browser tab offers it too. On demand.
const CodeEntry = lazyPage(() => import("../pwa/CodeEntry"), (m) => m.default);
// two small links must never cost the form: without their file (offline, a dropped request) there are none
const LegalLinks = lazyPage(() => import("../components/LegalLinks").catch(() => ({ default: () => null })), (m) => m.default);
/** M-3 (#1230): the link signs in only in the browser that asked for it (PKCE); a mail app may open it elsewhere. */
const TAB_NOTE = "Open the link in this same browser, or type the code from the email here. A link opened in another browser or in your mail app can't sign you in.";

/** `ended`: the server ended the session that was here. */
export function SignIn({ ended }: { ended?: Ended | null }) {
  useGlow("signin");
  const app = isStandalone();
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  const [err, setErr] = useState("");
  const title = useCardTitle(state === "sent");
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
    const field = CodeEntry.preload(); // the next card is drawn whole
    // Sign-in never creates an account (stakeholder, 24 Nov 2026): a new account needs an invite (/register). For an
    // email without an account Supabase sends nothing and answers otp_disabled.
    const { error } = await supa.auth.signInWithOtp({ email,
      options: { shouldCreateUser: false, emailRedirectTo: `${window.location.origin}/?${FROM_SIGNIN}` } });
    if (error) { setErr(isNoAccount(error) ? NO_ACCOUNT : plainError(error)); setState("error"); return; }
    await field;
    through("step", () => setState("sent"));
  }

  return (
    <div className="center" role="main">
      <form className="card" onSubmit={send} noValidate>
        <div className="brand-row"><Logo animate idle large />
          <span className="pill">PAPER</span></div>
        {state === "sent" ? (
          <>
            {app ? (
              <>
                <h1 {...title} style={{ margin: 0, fontSize: "var(--t-lg)" }}>Enter the code from your email</h1>
                <p className="muted" style={{ margin: 0 }}>{APP_SENT(email)}</p>
                <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>{APP_NOTE}</p>
              </>
            ) : (
              <>
                <h1 {...title} style={{ margin: 0, fontSize: "var(--t-lg)" }}>Check your email</h1>
                <p className="muted" style={{ margin: 0 }}>We sent a sign-in link and code to {email}. They work once and expire in an hour.</p>
                <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>{TAB_NOTE}</p>
              </>
            )}
            <Suspense><CodeEntry email={email} /></Suspense>
            <button type="button" onClick={() => through("step", () => setState("idle"))}>Use a different email</button>
          </>
        ) : (
          <>
            <h1 {...title} style={{ margin: 0, fontSize: "var(--t-lg)" }}>Sign in</h1>
            {problem && <p className="loss" style={{ margin: 0 }} role="alert" data-state="link-problem">{LINK_PROBLEM_TEXT[problem]}</p>}
            {ended && <p style={{ margin: 0 }} role="status">{ENDED[ended]}</p>}
            <p style={{ margin: 0 }}>{ABOUT}</p>
            <p className="muted" style={{ margin: 0 }}>{app ? APP_LEAD
              : "We'll email you a one-time link and code; no password."}</p>
            <label className="cap" htmlFor="email">Email</label>
            <input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            {state === "error" && <p className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
            <button className="primary" disabled={state === "sending"}>{state === "sending" ? "Sending…" : app ? "Email me a code" : "Email me a link"}</button>
            <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>Got an invite? <a href="/register">Register with your code</a>.</p>
          </>
        )}
        <Suspense><LegalLinks /></Suspense>
      </form>
    </div>
  );
}

/** Signed in, but this dashboard belongs to another account (or the check failed): nothing of it is shown.
 *  Audit 4, M-4 (#1231): a check that failed for want of a connection is not about ownership. Offline (the device says
 *  so, or the check never got an answer) it says "You seem to be offline", offers Try again only and tries again by
 *  itself when the connection is back; Sign out is kept off that screen, as signing in again needs the email. */
export function NotOwner({ failed, retry, error, paused }: { failed: boolean; retry: () => void; error?: unknown; paused?: boolean }) {
  const online = useOnline();
  const { offline, unreachable, title, why } = gateWords({ failed, online, paused, error });
  useEffect(() => {
    if (!failed) return;
    const again = () => retry();
    window.addEventListener("online", again);
    const id = setInterval(again, 15_000); // R3-APP-5: a dead spot often leaves the device "online", so that event never comes
    return () => { window.removeEventListener("online", again); clearInterval(id); };
  }, [failed, retry]);
  return (
    <div className="center" role="main"><div className="card" data-state={offline ? "offline" : unreachable ? "db-unreachable" : undefined}>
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
  const [ids, setIds] = useState(fromSession.map((f) => f.id));
  const [code, setCode] = useState("");
  const [state, setState] = useState<"idle" | "checking" | "error">("idle");
  const [err, setErr] = useState("");
  // The account's factors as the server has them now (the session's copy is from when its token was issued). R28-APP-2: none is
  // left (removed elsewhere, or after a lost phone): a renewed session says so and the gate asks for no code. Once for each look;
  // that no app was found is said only when it did not let this device in. True: it did, and the gate takes this card away.
  const [looking, setLooking] = useState(true);
  const look = async () => {
    const { data } = await supa.auth.mfa.listFactors().catch(() => ({ data: null }));
    if (data) setIds(data.totp.map((f) => f.id));
    const s = data && !data.totp.length ? (await supa.auth.refreshSession().catch(() => null))?.data.session : null;
    if (s && !needsCode(aalOf(s))) return true;
    setLooking(false);
    return false;
  };
  useEffect(() => { void look(); }, []);

  async function check(e: React.FormEvent) {
    e.preventDefault();
    if (!ids.length || !isCode(code)) return;
    setState("checking");
    const { error } = await tryCode(supa.auth.mfa, ids, code);
    if (error) { if (isGone(error)) { setLooking(true); if (await look()) return; } setErr(codeError(error)); setState("error"); setCode(""); }
    // right: the button keeps "Checking…" until the gate takes this card away
  }

  return (
    <div className="center" role="main">
      <form className="card" onSubmit={check}>
        <div className="brand-row"><Logo large /><span className="pill">PAPER</span></div>
        <h1 style={{ margin: 0, fontSize: "var(--t-lg)" }}>Enter your code</h1>
        <p className="muted" style={{ margin: 0 }}>{MFA_LEAD(session.user.email)}</p>
        <label className="cap" htmlFor="mfa-code">6-digit code</label>
        <input id="mfa-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]*" maxLength={7} required
          value={code} onChange={(e) => setCode(e.target.value)} aria-describedby={state === "error" ? "mfa-err" : undefined} />
        {state === "error" && ids.length > 0 && <p id="mfa-err" className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
        {!ids.length && !looking && <p className="loss" style={{ margin: 0 }} role="alert">{NO_FACTOR}</p>}
        <button className="primary" disabled={state === "checking" || !ids.length || !isCode(code)}>
          {state === "checking" ? "Checking…" : "Continue"}</button>
        <button type="button" onClick={() => supa.auth.signOut()}>Sign out</button>
        {/* W4-13 (#1227): the written way back in without the app */}
        <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>{LOST_AUTHENTICATOR.replace(" here in Settings", " in Settings")}</p>
      </form>
    </div>
  );
}
